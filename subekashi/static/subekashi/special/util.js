// スペシャルデザインボタンを表示
function add_special_button(
    buttonContent = `<i class="fas fa-magic"></i><span class="icon-p-big">スペシャルデザイン</span>`,
) {
    const actionButtonsEle = document.getElementsByClassName("action-buttons")[0];
    // 編集/削除ボタンがある場合、消去
    actionButtonsEle.querySelector('a[href$="/edit/"]')?.remove()
    actionButtonsEle.insertAdjacentHTML(
        "afterbegin",
        `<button type="button" id="special-button" class="action-button">${buttonContent}</button>`,
    );
    actionButtonsEle.children[0].addEventListener("click", () => {
        window.special();
    });
}

// 歌詞をドットフォントに変更 
function dot_lyrics() {
    const lyricsEle = document.getElementById("lyrics");
    lyricsEle.style.fontFamily = "'k8x12s', sans-serif, Meiryo";
}

function initRain() {
    window.raining = new Raining();
}

// 雨を降らす
class Raining {
    canvas = document.createElement("canvas");
    ctx = this.canvas.getContext("2d");

    rainCount = 64;
    rainAngle = Math.PI / -32;
    rainSpeed = 48;

    animating = true;

    /**@type {Raindrop[]} */
    raindrops = [];

    onResize = () => this.resizeCanvas()

    constructor() {
        this.canvas.id = "rain-canvas";
        document.body.appendChild(this.canvas);
        this.ctx = this.canvas.getContext("2d");
        this.resizeCanvas();
        window.addEventListener("resize", this.onResize);

        // 初期化
        this.createRain();
        this.animateRain();
    }

    // キャンバスサイズの初期化とリサイズ対応
    resizeCanvas() {
        this.canvas.width = window.innerWidth;
        this.canvas.height = window.innerHeight;
    }

    createRain() {
        // 雨粒の生成
        for (let i = 0; i < this.rainCount; i++) {
            this.raindrops.push(new Raindrop(this));
        }
    }

    animateRain() {
        if (!this.animating) return;
        this.ctx.clearRect(0, 0, this.canvas.width, this.canvas.height);
        for (const drop of this.raindrops) {
            drop.update();
            drop.draw();
        }
        requestAnimationFrame(() => this.animateRain());
    }

    resume() {
        if (this.animating || !this.canvas) return;
        this.animating = true;
        this.animateRain();
    }

    pause() {
        this.animating = false;
    }

    destroy() {
        this.animating = false;
        this.canvas.remove();

        // 参照を消してメモリを解放
        this.canvas = null;
        this.raindrops = [];
        if (window.raining === this) window.raining = undefined;
    }
}

// 雨粒クラス
class Raindrop {
    /**
     * @param {Raining} raining
     */
    constructor(raining) {
        this.raining = raining;
        this.reset(true);
    }

    reset(initial = false) {
        const canvas = this.raining.canvas;
        const angleOffset = Math.tan(this.raining.rainAngle);
        const overshoot = canvas.height * angleOffset;
        const marginX = Math.abs(overshoot);

        // xを画面の左外から右外までの範囲にランダム配置
        this.x = Math.random() * (canvas.width + marginX * 2) - marginX;
        this.y = initial
            ? Math.random() * canvas.height
            : -Math.random() * canvas.height;
        this.length = 50 + Math.random() * 30;
        this.speedX = this.raining.rainSpeed * Math.tan(this.raining.rainAngle);
        this.speedY = this.raining.rainSpeed;
    }

    update() {
        const canvas = this.raining.canvas;
        this.x += this.speedX;
        this.y += this.speedY;

        // 画面外に出たらリセット
        if (
            this.y > canvas.height ||
            this.x > canvas.width + 100 ||
            this.x < -100
        ) {
            this.reset();
        }
    }

    draw() {
        const ctx = this.raining.ctx;
        ctx.beginPath();
        ctx.moveTo(this.x, this.y);
        ctx.lineTo(
            this.x + this.length * Math.sin(this.raining.rainAngle),
            this.y + this.length * Math.cos(this.raining.rainAngle),
        );
        ctx.strokeStyle = "#777";
        ctx.lineWidth = 2;
        ctx.stroke();
    }
}

function kyouiku() {
    const lyricsEl = document.getElementById('lyrics');
    lyricsEl.style.display = 'none';

    const existing = document.getElementById('kyouiku-stage');
    if (existing) existing.remove();

    const lines = lyricsEl.innerHTML
        .split(/<br\s*\/?>/i)
        .map(l => l.replace(/<[^>]+>/g, '').trim())
        .filter(l => l);

    // フォントサイズを vw 比率で定義（画面幅の何%か）
    const KEYFRAMES_VW = [
        { s: 0.00, fontVw: 30, opacity: 0 },  // 画面幅の30%
        { s: 0.10, fontVw: 26, opacity: 1 },
        { s: 0.30, fontVw: 15, opacity: 1 },
        { s: 0.50, fontVw: 7, opacity: 1 },
        { s: 0.70, fontVw: 3.5, opacity: 1 },
        { s: 0.85, fontVw: 1.8, opacity: 1 },
        { s: 1.00, fontVw: 0.6, opacity: 0 },
    ];

    const STEP_PER_LINE = 400;  // 200 → 400
    const LINE_DURATION = 600;
    const TOTAL_HEIGHT = lines.length * STEP_PER_LINE + LINE_DURATION + 300;

    const stageEl = document.createElement('div');
    stageEl.id = 'kyouiku-stage';
    stageEl.style.cssText =
        `width: 100%; height: ${TOTAL_HEIGHT}px; position: relative;`;
    lyricsEl.insertAdjacentElement('afterend', stageEl);

    if (!document.getElementById('kyouiku-style')) {
        const style = document.createElement('style');
        style.id = 'kyouiku-style';
        style.textContent = `
      .kyouiku-line {
        position: fixed;
        top: 50vh;
        left: 50%;
        transform: translateX(-50%) translateY(-50%);
        white-space: nowrap;
        letter-spacing: 0.12em;
        line-height: 1;
        opacity: 0;
        color: #fff;
        pointer-events: none;
        z-index: 9999;
      }
    `;
        document.head.appendChild(style);
    }

    const lineEls = lines.map(text => {
        const el = document.createElement('div');
        el.className = 'kyouiku-line';
        el.textContent = text;
        document.body.appendChild(el);
        return el;
    });

    function lerp(a, b, t) { return a + (b - a) * t; }
    function clamp(v, lo, hi) { return Math.max(lo, Math.min(hi, v)); }
    function ease(t) { return t < 0.5 ? 2 * t * t : -1 + (4 - 2 * t) * t; }

    // vw比率 → px に変換したキーフレームを生成
    function buildKeyframes() {
        const vw = window.innerWidth;
        return KEYFRAMES_VW.map(kf => ({
            s: kf.s,
            font: vw * kf.fontVw / 100,
            opacity: kf.opacity,
        }));
    }

    function sampleKeyframes(kfs, s) {
        if (s <= kfs[0].s) return { ...kfs[0] };
        const last = kfs[kfs.length - 1];
        if (s >= last.s) return { ...last };
        for (let i = 0; i < kfs.length - 1; i++) {
            const a = kfs[i], b = kfs[i + 1];
            if (s >= a.s && s <= b.s) {
                const t = ease((s - a.s) / (b.s - a.s));
                return {
                    font: lerp(a.font, b.font, t),
                    opacity: lerp(a.opacity, b.opacity, t),
                };
            }
        }
    }

    function update() {
        const kfs = buildKeyframes();  // 毎フレーム現在のvwで計算
        const stageTop = stageEl.getBoundingClientRect().top + window.scrollY;
        const scrollInStage = window.scrollY - stageTop + window.innerHeight / 2;

        lineEls.forEach((el, i) => {
            const start = i * STEP_PER_LINE;
            const end = start + LINE_DURATION;

            if (scrollInStage <= start || scrollInStage >= end) {
                el.style.opacity = '0';
                return;
            }

            const s = clamp((scrollInStage - start) / LINE_DURATION, 0, 1);
            const kf = sampleKeyframes(kfs, s);

            el.style.fontSize = kf.font + 'px';
            el.style.opacity = clamp(kf.opacity, 0, 1);
            el.style.color = '#fff';
        });
    }

    window.addEventListener('scroll', update, { passive: true });

    // リサイズ時も再計算（フォントサイズが追従する）
    window.addEventListener('resize', update, { passive: true });

    update();
}