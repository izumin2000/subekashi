// 評価された点数を送信
async function setScore(id, score) {
    const csrf = await getCSRF();
    await fetch(
        baseURL() + "/api/ai/" + id + "/?format=json",
        {
            method: "PUT",
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': csrf
            },
            body: JSON.stringify(
                {
                    "score": score,
                }
            )
        }
    )
}

// 再作成（reload()だけだとブラウザのスクロール位置復元機能により
// スクロール位置が保持されてしまうことがあるため、明示的に無効化してから
// ページ上部に戻す）
function regenerate() {
    if ('scrollRestoration' in history) {
        history.scrollRestoration = 'manual';
    }
    window.scrollTo(0, 0);
    location.reload();
}

// 最高の行をコピー
function copyBest() {
    // コピーするテキストを抽選
    const aiInstEles = document.getElementsByClassName("ai-ins");
    copyText = ""
    for (const aiInstEle of aiInstEles) {
        isBest = aiInstEle.children[1].children[8].checked;
        if (isBest) {
            copyText += aiInstEle.children[0].innerText + "\n";
        }
    }
    
    // コピーできない環境なら
    if (!Boolean(navigator.clipboard)) {
        showToast("error", "エラーが発生しました。");
        return;
    }

    // 最高評価の歌詞が無いのなら
    if (!copyText) {
        showToast("warning", "コピーする行がありません。");
        return;
    }

    // コピー処理
    navigator.clipboard.writeText(copyText);
    showToast("ok", "コピーしました。");
}

document.querySelectorAll("input[data-score]").forEach(radioEle => {
    radioEle.addEventListener("input", () => {
        // 単語を入れ替えた行は画面の歌詞と保存されている歌詞が違うため、評価を送らない
        if (radioEle.closest(".ai-ins").querySelector(".word-token-swapped")) return;
        // 5点はトップへの掲載を意味し、管理サイトでしか付けられないため、「最高」は送らずコピーする行の選択にだけ使う（#1412）
        const score = Number(radioEle.dataset.score);
        if (score === 5) return;
        setScore(radioEle.dataset.aiId, score);
    });
});
document.getElementById("copy").addEventListener("click", copyBest);
document.getElementById("regenerate").addEventListener("click", regenerate);

showToast("ok", "歌詞を作成しました。");