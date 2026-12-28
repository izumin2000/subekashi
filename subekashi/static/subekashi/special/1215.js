const BPM = 143,
  /**@type {typeof document.createElement} */
  cEl = (...args) => document.createElement(...args),
  /**@type {typeof document.getElementById} */
  gID = (...args) => document.getElementById(...args),
  body = document.body;

document.addEventListener("DOMContentLoaded", () => {
  const buttonContent = `<i class="fas fa-magic"></i><span class="icon-p-big">スペシャルデザイン</span>`;

  const actionButtonsEle = document.querySelector(".action-buttons");
  actionButtonsEle.querySelector('a[href$="/edit/"]')?.remove();
  actionButtonsEle.insertAdjacentHTML(
    "afterbegin",
    `<button type="button" id="special-button" class="action-button">${buttonContent}</button>`,
  );
  actionButtonsEle
    .querySelector("#special-button")
    .addEventListener("click", () => {
      special();
    });
});

function special() {
  // スペシャルデザインボタンを除去
  document.querySelector(".action-buttons>button").remove();

  // スペシャルボタン押下時の処理

  // 背景色の変更
  body.style.transition = "background 0.5s ease";
  body.style.background = "#91372b";

  // 歌詞の行間を開ける
  const lyrics = gID("lyrics");
  if (lyrics) lyrics.style.lineHeight = "350%";

  // train approaching...
  const setProgress = showTrainApproaching();

  // アニメーションオブジェクト
  const triangleSvg = `<svg width="456" height="396" viewBox="0 0 304 264"><path d="M 152 2.5 2 262.5 h 300 z" style="fill: none; stroke: #ffffff; stroke-width: 2;"></path></svg>`;
  const bgElement = cEl("div");
  bgElement.className = "special-object";
  bgElement.innerHTML = `
  <div id="special-square" >
    <div class="square-animation"></div>
    <div class="moving-object"></div>
    <div id="special-delayed" class="moving-object zero-opacity"></div>
  </div>

  <div id="special-triangle" class="zero-opacity">
    <div class="triangle-main">${triangleSvg}</div>
    <div class="triangle-animation">${triangleSvg}</div>
    <div class="moving-object"></div>
  </div>`;
  body.append(bgElement);

  // アニメーションオブジェクトを変化させるためのマーカーを取得
  const markers = getLyricMarkers();

  // スクロール時の挙動
  let nowState = "";
  function onScroll() {
    const scrollTop = window.scrollY || window.pageYOffset;
    const maxScroll =
      document.documentElement.scrollHeight - window.innerHeight;
    let progress = 0;
    if (maxScroll > 0)
      progress = Math.max(0, Math.min(1, scrollTop / maxScroll));
    setProgress(progress);

    // アニメーションオブジェクトの形態変化を計算する

    if (!markers) return;
    // 下にメニューがある場合もあったりするので、スクロール位置は若干上にいる扱い
    // マーカーの位置は、クリック時のスクロール位置やリサイズで変わるので毎回測る
    const nowShowing = window.innerHeight - 100;
    const marking = markers.findLast(
      (m) => m.el.getBoundingClientRect().top < nowShowing,
    );

    /**@type {"4"|"3"|"4-twice"} */
    let newState = "4";
    switch (marking?.name) {
      case "start3":
        newState = "3";
        break;
      case "starttwice":
        newState = "4-twice";
        break;
      default:
        newState = "4";
        break;
    }
    if (nowState === newState) return;
    nowState = newState;
    const sq = gID("special-square");
    const tr = gID("special-triangle");
    const de = gID("special-delayed");

    if (newState.startsWith("4")) {
      if (sq) sq.classList.remove("zero-opacity");
      if (tr) tr.classList.add("zero-opacity");

      if (newState === "4-twice" && de) de.classList.remove("zero-opacity");
      else de.classList.add("zero-opacity");
    } else if (newState.startsWith("3")) {
      if (tr) tr.classList.remove("zero-opacity");
      if (sq) sq.classList.add("zero-opacity");
    }
  }

  window.addEventListener("scroll", onScroll, { passive: true });
  window.addEventListener("resize", onScroll, { passive: true });
  onScroll();
}

const width = 280;

const css = `
.special-main{
	position: fixed;
	left: 20px;
	bottom: 20px;
}
.special-text{
	font-family: k8x12s, sans-serif, Meiryo;
	color: #fffd;
	font-size: 40px;
	margin-bottom: 10px;
}
.special-progress{
	display: flex;
	align-items: center;
}
.special-barOuter{
	border: 2px solid #fffd;
	width: ${width + 14}px;
}
.special-barInner{
	background-color: #fffd;
	margin: 7px 5px;
	height: 12px;
}
.special-number{
  font-family: k8x12s, sans-serif, Meiryo;
	color: #fffd;
	font-size: 40px;
  margin-left: 10px;
  width: 1em;
  text-align: center;
}
.special-percentage{
  font-family: k8x12s, sans-serif, Meiryo;
	color: #fffd;
	font-size: 40px;
}

@media (max-width: 960px) {
  .special-main{
	  bottom: 70px;
  }
}

/* ---↑ train approaching / 背景アニメーション ↓ --- */

.special-object {
  pointer-events: none;

  --square-time: ${240 / BPM}s;
  --triangle-time: ${180 / BPM}s;
  --scale-size: 1.5;

  --square-size-width: 300px;
  --square-size-height: 300px;
}

#special-square {
  position: fixed;
  top: 50%;
  left: 50%;
  border: 2px solid #fff;
  width: var(--square-size-width);
  height: var(--square-size-height);
  transform: translate(-50%,-50%) rotateZ(45deg);
}

@keyframes outer-animation {
  0% {
    transform: none;
    opacity: 1;
  }
  80% {
    transform: scale(var(--scale-size));
    opacity: 0;
  }
  100% {
    transform: scale(var(--scale-size));
    opacity: 0;
  }
}

.square-animation {
  position: absolute;
  top: -2px;
  left: -2px;
  border: 2px solid #fff;
  width: var(--square-size-width);
  height: var(--square-size-height);
  animation: outer-animation calc(var(--square-time) / 4) infinite ease-out;
}

@keyframes square-moving-object {
  0% {
    top: 0px;
    left: 0px;
  }
  25% {
    top: 0px;
    left: var(--square-size-width);
  }
  50% {
    top: var(--square-size-height);
    left: var(--square-size-width);
  }
  75% {
    top: var(--square-size-height);
    left: 0px;
  }
  100% {
    top: 0px;
    left: 0px;
  }
}

.moving-object {
  position: absolute;
  transform: translate(-8px, -8px);
  width: 16px;
  height: 16px;
  background-color: #ffff;
  border-radius: 9999px;
  box-shadow: 0 0 4px #fff;
}

#special-square > .moving-object {
  animation: square-moving-object var(--square-time) infinite linear;
}

#special-square > .moving-object#special-delayed {
  animation-delay: calc(var(--square-time) / -2);
}

#special-triangle {
  position: fixed;
  top: 50%;
  left: 50%;
  transform: translate(-50%,-50%);
}

.triangle-animation {
  position: absolute;
  top: -7px;
  left: -1px;
  animation: outer-animation calc(var(--triangle-time) / 3) infinite ease-out;
}

@keyframes triangle-moving-object {
  0% {
    top: 0px;
    left: 225px;
  }
  33% {
    top: 393px;
    left: 451px;
  }
  66% {
    top: 393px;
    left: 3px;
  }
  100% {
    top: 0px;
    left: 226px;
  }
}
#special-triangle > .moving-object {
  animation: triangle-moving-object var(--triangle-time) infinite linear;
}

.zero-opacity {
  opacity: 0;
}
`;

function showTrainApproaching() {
  gID("train-approaching")?.remove();

  const style = cEl("style"),
    main = cEl("div"),
    text = cEl("p"),
    progress = cEl("div"),
    barOuter = cEl("div"),
    barInner = cEl("div"),
    number = cEl("span"),
    percentage = cEl("span");

  style.textContent = css;
  document.head.appendChild(style);

  main.id = "train-approaching";
  main.className = "special-main";

  text.className = "special-text";
  text.innerText = "train approaching...";

  progress.className = "special-progress";
  barOuter.className = "special-barOuter";
  barInner.className = "special-barInner";

  number.className = "special-number";
  number.innerText = "0";

  percentage.className = "special-percentage";
  percentage.innerText = "%";

  barOuter.append(barInner);
  progress.append(barOuter, number, percentage);
  main.append(text, progress);
  body.append(main);

  /**
   * @param {number} percentage 0~1
   */
  function setPercentage(percentage) {
    number.innerText = "" + Math.round(percentage * 100);
    barInner.style.width = `${percentage * width}px`;
  }
  return setPercentage;
}

/**
 * @typedef {object} Marker
 * @prop {Element} el
 * @prop {string} name
 */

function getLyricMarkers() {
  const lyrics = gID("lyrics");
  if (!lyrics) return;

  const markings = [
    [14, "start3"],
    [21, "end3"],
    [31, "start3"],
    [38, "end3"],
    [47, "starttwice"],
  ];

  return markings
    .map(
      /**@returns {Marker}*/ (marking) => ({
        name: marking[1],
        el: lyrics.children[marking[0]],
      }),
    )
    .filter((m) => m.el);
}
