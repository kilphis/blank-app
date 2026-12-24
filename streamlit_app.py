"""影当てクイズ(3D モデルの影を見て、何かを4択で当てる)。

ルールと点数は Python(st.session_state)が持ち、3D の表示だけを部品(JS)に任せる。
モデルの一覧は data.js、3D モデルは models/ にある。
"""

import base64
import json
import mimetypes
import random
import re
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).parent

# 調整する数値はここ
QUESTIONS_PER_GAME = 10
CHOICES = 4
# 見せる向き。(横に回す角度(最初の向きからの差), 真上からの傾き)。後ろほど分かりやすい
VIEWS = [(0, 2), (0, 40), (60, 72), (150, 80)]
STAGE_PX = 560

VIEWER_JS = """
const LIB = "https://cdn.jsdelivr.net/npm/@google/model-viewer@4.4.0/dist/model-viewer.min.js";

export default async function ({ parentElement, data }) {
  const stage = parentElement.querySelector(".stage");
  stage.latest = data;  // 読み込みを待つ間に次の描画が来たら、新しいほうを使う
  try {
    await import(LIB);
  } catch {
    stage.textContent = "3D 表示の部品を読み込めませんでした(ネット接続が要ります)。";
    return;
  }
  const d = stage.latest;
  let viewer = stage.querySelector("model-viewer");

  // 同じ問題の間は作り直さず、向きだけ変える(なめらかに回る)
  if (!viewer || viewer.dataset.question !== d.question) {
    viewer = document.createElement("model-viewer");
    viewer.dataset.question = d.question;
    viewer.className = "shadow";
    viewer.setAttribute("alt", "3Dモデルの影");
    viewer.setAttribute("min-camera-orbit", "auto 0deg auto");
    viewer.setAttribute("max-camera-orbit", "auto 180deg auto");
    viewer.setAttribute("interaction-prompt", "none");
    viewer.setAttribute("camera-orbit", d.orbit);
    viewer.addEventListener("load", () => viewer.jumpCameraToGoal());
    viewer.addEventListener("error", () => { stage.textContent = "モデルを読み込めませんでした。"; });
    viewer.src = d.src;
    stage.replaceChildren(viewer);
  }
  viewer.cameraOrbit = d.orbit;
  viewer.classList.toggle("shadow", !d.done);
  viewer.toggleAttribute("camera-controls", d.done);
  viewer.toggleAttribute("auto-rotate", d.done);
}
"""

VIEWER_CSS = """
.stage { border-radius: 16px; overflow: hidden;
  background: radial-gradient(circle at 50% 40%, #fff 0%, #fdf6e3 55%, #eee4cd 100%); }
model-viewer { width: 100%; height: 100%; transition: filter .6s; }
model-viewer.shadow { filter: brightness(0); }
"""


def load_questions() -> list[dict]:
    """data.js(window.QUESTIONS = [...])から問題を読む。"""
    text = (ROOT / "data.js").read_text()
    return json.loads(text[text.index("[") : text.rindex("]") + 1])


def data_url(path: Path, mime: str) -> str:
    return f"data:{mime};base64,{base64.b64encode(path.read_bytes()).decode()}"


@st.cache_data
def model_url(src: str) -> str:
    """部品はファイルを読めないので、モデルを data URL にして渡す。"""
    path = ROOT / src
    if path.suffix == ".glb":
        return data_url(path, "model/gltf-binary")
    # .gltf は別ファイル(数値と画像)を参照するので、中に埋め込む
    gltf = json.loads(path.read_text())
    for item in gltf.get("buffers", []) + gltf.get("images", []):
        uri = item.get("uri", "")
        if uri and not uri.startswith("data:"):
            file = path.parent / uri
            mime = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
            item["uri"] = data_url(file, mime)
    body = base64.b64encode(json.dumps(gltf).encode()).decode()
    return f"data:model/gltf+json;base64,{body}"


def start() -> None:
    s = st.session_state
    s.order = random.sample(ALL, min(QUESTIONS_PER_GAME, len(ALL)))
    s.index, s.score, s.results = 0, 0, []
    s.game = s.get("game", 0) + 1
    ask()


def ask() -> None:
    s = st.session_state
    q = s.order[s.index]
    s.step, s.points, s.done, s.wrong = 0, len(VIEWS), False, set()
    s.base = random.randrange(360)
    others = sorted({x["answer"] for x in ALL} - {q["answer"]})
    s.labels = random.sample(others, min(CHOICES - 1, len(others))) + [q["answer"]]
    random.shuffle(s.labels)
    s.message = "この影は何でしょう?"


def turn() -> None:
    s = st.session_state
    if s.done or s.step >= len(VIEWS) - 1:
        return
    s.step += 1
    s.points = max(s.points - 1, 1)


def guess(label: str) -> None:
    s = st.session_state
    if s.done or label in s.wrong:
        return
    if label == s.order[s.index]["answer"]:
        return finish(True)
    s.wrong.add(label)
    s.points -= 1
    if s.points <= 0:
        return finish(False)
    s.message = "ちがうようです。"
    s.step = min(s.step + 1, len(VIEWS) - 1)


def finish(correct: bool) -> None:
    s = st.session_state
    q = s.order[s.index]
    got = s.points if correct else 0
    s.done = True
    s.score += got
    s.results.append({**q, "got": got})
    s.message = f"正解! +{got} 点" if correct else f"正解は「{q['answer']}」でした。"


def next_question() -> None:
    s = st.session_state
    s.index += 1
    if s.index < len(s.order):
        ask()


def md(text: str) -> str:
    return re.sub(r"([\\`*_\[\]<>~$:])", r"\\\1", text)


def credit(m: dict) -> str:
    """外部のモデルを使うときのクレジット表示。"""
    if not m.get("url"):
        return "コードで組んだ自作モデル"
    return (
        f"[{md(m['name'])}]({m['url']}) / [{md(m['author'])}]({m['authorUrl']})"
        f" / {md(m['license'])}(テクスチャを縮小)"
    )


def show_result() -> None:
    s = st.session_state
    st.metric("結果", f"{s.score} / {len(s.order) * len(VIEWS)} 点")
    st.subheader("使ったモデル")
    for r in s.results:
        tail = f" — {credit(r)}" if r.get("url") else ""
        st.markdown(f"- {md(r['answer'])} {r['got']}点{tail}")
    st.button("もう一度", on_click=start, type="primary", shortcut="Enter")


def show_question() -> None:
    s = st.session_state
    q = s.order[s.index]
    turned, tilt = VIEWS[s.step]
    orbit = f"{s.base}deg 72deg 105%" if s.done else f"{s.base + turned}deg {tilt}deg 105%"

    left = "" if s.done else f" ・ いま当てると {s.points} 点"
    st.caption(f"{s.index + 1} / {len(s.order)} 問 ・ {s.score} 点{left}")
    stage, panel = st.columns([3, 1], gap="medium")
    with stage:
        viewer(
            key="viewer",
            data={"question": f"{s.game}-{s.index}", "src": model_url(q["src"]), "orbit": orbit, "done": s.done},
        )
    with panel:
        st.markdown(f"**{md(s.message)}**")
        for i, label in enumerate(s.labels):
            text = f"~~{md(label)}~~" if label in s.wrong else md(label)
            if s.done and label == q["answer"]:
                text = f"✅ {text}"
            st.button(
                text,
                key=f"choice{i}",
                on_click=guess,
                args=(label,),
                disabled=s.done or label in s.wrong,
                shortcut=str(i + 1),
                width="stretch",
            )
        if s.done:
            st.markdown(credit(q))
            label = "次へ" if s.index + 1 < len(s.order) else "結果を見る"
            st.button(label, on_click=next_question, type="primary", shortcut="Enter", width="stretch")
        else:
            st.button("少し回して見る", on_click=turn, disabled=s.step >= len(VIEWS) - 1, shortcut="T", width="stretch")


st.set_page_config(page_title="影当てクイズ", layout="wide")
st.title("影当てクイズ")

ALL = load_questions()
if len(ALL) < CHOICES:
    st.error("モデルがまだありません。")
    st.stop()

viewer = st.components.v2.component(
    "shadow_viewer",
    html=f'<div class="stage" style="height:{STAGE_PX}px"></div>',
    css=VIEWER_CSS,
    js=VIEWER_JS,
)

if "order" not in st.session_state:
    start()
if st.session_state.index < len(st.session_state.order):
    show_question()
else:
    show_result()
