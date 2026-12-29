function changeLyricsDesign() {
    const lyricsEle = document.getElementById("lyrics");
    lyricsEle.style.lineHeight = '300px';
    lyricsEle.style.fontSize = '36px';
    lyricsEle.innerText = `
        携帯ゲーム機の、
        蓋は消えたけど。
        ただ崩れてく此の夢は、
        溶けて無くなる。
        夜明けの時間は、
        もう進まない。
        ただ呼ぶだけの雨粒は、
        盲言の如く。
        それは不可逆的な理を、
        生み出した終焉。
        戯れに欠いた現実は、
        枯れてゆくのでした。




        手のひらで描いた、
        円は質すけど。
        枯れてゆく心を見つめ、
        冷たくなるの。
        霞んた頭蓋の、
        外に出かけて。
        捻れた現実を少しずつ、
        受けれてゆく。
        それは不可逆的な理を、
        生み出した終焉。
        戯れに欠いた現実は、
        全て歌詞の所為です。










        それは不可逆的な理を、
        生み出した終焉。
        戯れに欠いた現実は、
        全て■■の所為です。
        潜在空間に、
        見つめられたのか。


    `
}


let currentPlayController = null;
var defaultActionButtonsEle = document.getElementsByClassName("action-buttons")[0];
async function play() {
    // 前の処理があれば中止
    if (currentPlayController) {
        currentPlayController.abort();
    }

    // 停止ボタンに変更
    const stopEle = `
    <div class="action-buttons">
        <button type="button" id="special-stop-button" class="action-button"><i class="fas fa-stop"></i><span class="icon-p-big">停止</span></button>
    </div>
    `;
    defaultActionButtonsEle.innerHTML = stringToHTML(stopEle).innerHTML;
    document.getElementById("special-stop-button").addEventListener("click", stop);
    defaultActionButtonsEle.style.position = "sticky";
    defaultActionButtonsEle.style.top = "15px";
    defaultActionButtonsEle.style.zIndex = '9999';
    defaultActionButtonsEle.style.opacity = '0.5';

    // 新しいAbortControllerを作成
    const controller = new AbortController();
    const signal = controller.signal;
    currentPlayController = controller;

    // 埋め込みプレイヤーの高さで歌詞の位置がずれ、自動スクロールと音源が合わなくなるため消す（#1337）
    document.getElementById("embed")?.remove();
    changeLyricsDesign();
    const BEAT_TIME = 60 * 4 / 132;

    const audio = new Audio(`${baseURL()}/static/subekashi/special/4775.mp3`);
    audio.play();
    signal.addEventListener('abort', () => {
        audio.pause();
        audio.currentTime = 0;
    });

    try {
        // 歌詞の1行（300px）が2小節で流れる
        scrollWithAudio(audio, 5 * BEAT_TIME, 300 / (2 * BEAT_TIME), signal);

        await sleepWithAbort(25 * BEAT_TIME, signal);
        showToast("ok", "ーー・ ".repeat(16));

        await sleepWithAbort(6 * BEAT_TIME, signal);
        showToast("info", "ーー・ ・・・ー ".repeat(4));

        await sleepWithAbort(3 * BEAT_TIME, signal);
        showToast("ok", "ーー・ ".repeat(9));

        await sleepWithAbort(3.5 * BEAT_TIME, signal);
        showToast("info", "ーー・ ・・・ー ".repeat(3));

        await sleepWithAbort(19.5 * BEAT_TIME, signal);
        for (let i = 0; i < 10; i++) {
            if (signal.aborted) break;
            showToast("warning", "ーー・ ーー・ ーー・ ・・・ー ーー・ ーー・ ・・・ー");
            await sleepWithAbort(2.625 * BEAT_TIME, signal);
        }
        await sleepWithAbort(16 * BEAT_TIME, signal);
        stop();
    } catch (e) {
        if (e.name !== 'AbortError') {
            console.error('play aborted with error:', e);
        }
    }
}

function stop() {
    const playEle = `
        <div class="action-buttons">
            <button type="button" id="special-play-button" class="action-button"><i class="fas fa-play"></i><span class="icon-p-big">再生</span></button>
        </div>
    `
    defaultActionButtonsEle.innerHTML = stringToHTML(playEle).innerHTML;
    document.getElementById("special-play-button").addEventListener("click", play);

    if (currentPlayController) {
        currentPlayController.abort();
        currentPlayController = null;
    }
}

// タイマーの間隔は環境によって変わるため、音源の再生位置からスクロール位置を決める
function scrollWithAudio(audio, startSeconds, pixelsPerSecond, signal) {
    const update = () => {
        if (signal.aborted) return;
        if (audio.currentTime >= startSeconds) {
            document.documentElement.scrollTop = (audio.currentTime - startSeconds) * pixelsPerSecond;
        }
        requestAnimationFrame(update);
    };
    update();
}

// Abort対応sleep
function sleepWithAbort(seconds, signal) {
    return new Promise((resolve, reject) => {
        const timeout = setTimeout(resolve, seconds * 1000);
        signal.addEventListener('abort', () => {
            clearTimeout(timeout);
            reject(new DOMException('Aborted', 'AbortError'));
        });
    });
}

document.addEventListener("DOMContentLoaded", () => {
    const designedActionButtonsEle =
    `
    <div class="action-buttons">
        <button type="button" id="special-play-button" class="action-button"><i class="fas fa-play"></i><span class="icon-p-big">再生</span></button>
        <a href="/songs/4775/history/" class="action-button"><i class="fas fa-history"></i><span class="icon-p-big">編集履歴</span></a>
    </div>
    `
    defaultActionButtonsEle.innerHTML = stringToHTML(designedActionButtonsEle).innerHTML;
    document.getElementById("special-play-button").addEventListener("click", play);
});