// 作成結果（ai_result.html）の単語クリック入れ替え機能
// 入れ替えた歌詞が他の人に表示されないように、サーバーには保存せず画面の表示だけを書き換える（#1412）
(function () {
    let activePopup = null;

    function closeActivePopup() {
        if (activePopup) {
            activePopup.remove();
            activePopup = null;
        }
    }

    async function fetchCandidates(word, hinshi, katsuyou) {
        const params = new URLSearchParams({ word: word, hinshi: hinshi, katsuyou: katsuyou });
        try {
            const res = await fetch(baseURL() + "/api/word/candidates/?" + params.toString());
            // res.ok=falseは候補が0件（正常系のレスポンス）とは別物で、
            // スロットル（429）やサーバーエラーの可能性があるため、
            // 呼び出し元が「候補なし」と誤解しないようnull（通信エラー扱い）を返す
            if (!res.ok) return null;
            const data = await res.json();
            return data.candidates || [];
        } catch (e) {
            return null;
        }
    }

    function openCandidatePopup(tokenEle, candidates) {
        closeActivePopup();

        const popup = document.createElement("div");
        popup.className = "word-candidate-popup";

        candidates.forEach(function (candidate) {
            const btn = document.createElement("button");
            btn.type = "button";
            btn.textContent = candidate;
            btn.addEventListener("click", function (event) {
                event.stopPropagation();
                closeActivePopup();

                // 候補は元の単語と品詞・活用形が同じため、同じ単語を続けて入れ替えられる
                tokenEle.textContent = candidate;
                tokenEle.dataset.word = candidate;
                tokenEle.classList.add("word-token-swapped");
                showToast("ok", "入れ替えました。この行の評価は保存されません。");
            });
            popup.appendChild(btn);
        });

        // role="button"を持つtokenEleの子要素にせず、兄弟要素として
        // 挿入する（インタラクティブ要素の入れ子を避けるため）
        tokenEle.parentElement.appendChild(popup);
        activePopup = popup;
    }

    async function onWordTokenActivate(tokenEle) {
        if (activePopup && activePopup.parentElement === tokenEle.parentElement) {
            closeActivePopup();
            return;
        }

        const word = tokenEle.dataset.word;
        const hinshi = tokenEle.dataset.hinshi;
        const katsuyou = tokenEle.dataset.katsuyou;
        const candidates = await fetchCandidates(word, hinshi, katsuyou);

        if (candidates === null) {
            showToast("error", "通信エラーが発生しました。");
            return;
        }

        if (candidates.length === 0) {
            showToast("info", "入れ替え候補が見つかりませんでした。");
            return;
        }

        openCandidatePopup(tokenEle, candidates);
    }

    document.addEventListener("click", function (event) {
        const tokenEle = event.target.closest(".word-token");
        if (tokenEle) {
            onWordTokenActivate(tokenEle);
            return;
        }
        if (!event.target.closest(".word-candidate-popup")) {
            closeActivePopup();
        }
    });

    document.addEventListener("keydown", function (event) {
        if (event.key !== "Enter" && event.key !== " ") return;
        const tokenEle = event.target.closest(".word-token");
        if (!tokenEle) return;
        event.preventDefault();
        onWordTokenActivate(tokenEle);
    });
})();
