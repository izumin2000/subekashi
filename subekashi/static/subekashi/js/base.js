// ホスト名+ドメインの取得
function baseURL() {
    var currentURL = window.location.href;
    var protocolAndDomain = currentURL.split("//")[0] + "//" + currentURL.split("/")[2];
    return protocolAndDomain;
}

// 可変テキストエリア
document.querySelectorAll('textarea').forEach((textarea) => {
    textarea.oninput = function () {
        let clientHeight = textarea.clientHeight;
        textarea.style.height = clientHeight + 'px';
        let scrollHeight = textarea.scrollHeight;
        textarea.style.height = scrollHeight + 'px';
    };
});

// data-auto-submit属性を持つフォームは入力が変更されたら送信する
document.addEventListener('change', (event) => {
    const autoSubmitFormEle = event.target.closest('form[data-auto-submit]');
    if (autoSubmitFormEle) {
        autoSubmitFormEle.submit();
    }
});

// <input type="number">上でスクロールしても値が変わらないようにする
document.addEventListener('wheel', function(event) {
    if (event.target.type === 'number') {
        event.target.blur();
    }
}, { passive: true });

// DRFのAPIの取得
async function getJson(path) {
    const res = await fetch(`${baseURL()}/api/${path}`, { cache: "reload" });
    return await res.json();
}

// 指数バックオフ・直近のfetchから0.6秒未満の場合は無視し以前の実行をキャンセル
const jsonControllers = {};     // fromごとのAbortController
const lastFetchTimes = {};      // fromごとの最終fetch時間
const pendingRequests = {};     // 無視されたリクエストを記録

async function exponentialBackoff(path, from = "default", calling_func = () => {}) {
    const MAX_RETRY_COUNT = 5;
    const MIN_INTERVAL = 600;
    const now = Date.now();

    // 直近のfetchから0.6秒未満の場合は無視
    if (lastFetchTimes[from] && now - lastFetchTimes[from] < MIN_INTERVAL) {
        pendingRequests[from] = calling_func;       // 関数を記録
        setTimeout(() => {
            if (pendingRequests[from]) {
                const func = pendingRequests[from];
                delete pendingRequests[from];       // 予約を削除
                func();
            }
        }, MIN_INTERVAL - (now - lastFetchTimes[from]));
        return;
    }
    lastFetchTimes[from] = now;
    delete pendingRequests[from];       // 実行するので予約を削除

    // 以前のリクエストがあればキャンセル
    if (jsonControllers[from]) {
        jsonControllers[from].abort();
    }

    const jsonController = new AbortController();
    jsonControllers[from] = jsonController;

    for (let retry = 1; retry <= MAX_RETRY_COUNT; retry++) {
        try {
            const res = await fetch(`${baseURL()}/api/${path}`, {
                cache: "reload",
                signal: jsonController.signal // キャンセル可能にする
            });

            if (!res.ok) {
                throw new Error(`HTTP error! Status: ${res.status}`);
            }

            return await res.json();
        } catch (error) {
            // キャンセルされた場合は終了
            if (jsonController.signal.aborted) {
                return;
            }

            if (retry < MAX_RETRY_COUNT) {
                await sleep(0.2 * 2 ** retry);
            } else {
                throw error;
            }
        }
    }
}

// s秒間プログラムを停止 awaitが必須
function sleep(s) {
    return new Promise(resolve => setTimeout(resolve, s*1000));
}

// 文字列からHTML要素に変換
function stringToHTML(string, multi=false) {
    const devEle = document.createElement("div");
    devEle.innerHTML = string;
    htmls = devEle.children; 

    if (multi) {
        return htmls;
    }

    return htmls[0];
}

// HTMLのエスケープ
function escapeHtml(str = "") {
    return str.replace(/[&<>"']/g, s => ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;"
    })[s]);
}

/**
 * トーストをクライアントで動的に生成・表示する関数
 * @param {"info"|"ok"|"warning"|"error"} icon 
 * @param {string} text 
 */
async function showToast(icon, text) {
    const icons = {
        "info": "fas fa-info-circle info",
        "ok": "fas fa-check-circle ok",
        "warning": "fas fa-exclamation-triangle warning",
        "error": "fas fa-ban error"
    };
    const toastDiv = document.createElement("div");
    const contentP = document.createElement("p");
    const iconI = document.createElement("i");
    toastDiv.classList.add("toast")
    // 50文字越えの場合はlong用に
    if(text.length > 50) toastDiv.classList.add("long-time");
    iconI.className = icons[icon] ?? "";
    const closeBtn = document.createElement("button");
    closeBtn.className = "toast-close";
    closeBtn.textContent = "✕";
    closeBtn.addEventListener("click", () => toastDiv.remove());

    //組み立て
    contentP.appendChild(iconI);
    contentP.innerHTML += text;
    toastDiv.appendChild(contentP);
    toastDiv.appendChild(closeBtn);

    const toastContainerEle = document.getElementById('toast-container');
    if(!toastContainerEle) {
        console.error("#toast-container not found");
        return;
    }
    toastContainerEle.appendChild(toastDiv);
}

// song guesserの表示
function appendSongGuesser(songGuesser, toEle) {
    var songGuesserEle = stringToHTML(songGuesser);
    toEle.appendChild(songGuesserEle)
}

var songGuesserController;
async function getSongGuessers(text, to, signal, calling_func = () => {}) {
    var toEle = document.getElementById(to);
    while (toEle.firstChild) {
        toEle.removeChild(toEle.firstChild);
    }

    if (text == "") {
        return;
    }

    const loadingEle = document.createElement("span");
    loadingEle.classList.add("loading");
    toEle.appendChild(loadingEle);

    try {
        const songGuessers = await exponentialBackoff(`html/song_guessers?guesser=${encodeURIComponent(text)}`, "getSongGuessers", calling_func);
        if (!songGuessers) return;

        for (var songGuesser of songGuessers) {
            // キャンセルが要求されているか確認
            if (signal.aborted) {
                return;
            }

            appendSongGuesser(songGuesser, toEle);
            toEle.appendChild(loadingEle);   // 常に末尾へ移動
            await sleep(0.05);
        }
        loadingEle.remove();
    } catch (error) {
        console.error(error)
    }
}

// song guesser・原曲ボタンのクリック（songGuesserClick・categoryClickは各ページのJSで定義）
document.addEventListener('click', (event) => {
    const songGuesserEle = event.target.closest('.song-guesser[data-song-id]');
    if (songGuesserEle) {
        songGuesserClick(Number(songGuesserEle.dataset.songId));
        return;
    }

    const categoryEle = event.target.closest('#categorys button[data-song-id]');
    if (categoryEle) {
        categoryClick({
            id: categoryEle.dataset.songId,
            title: categoryEle.dataset.songTitle,
            authors: [{ name: '全てあなたの所為です。' }]
        });
    }
});

// グローバルヘッダーの取得
var globalHeaderEle, globalItemEles;
const GLOBAL_HEADER_CACHE_KEY = "globalHeaderCache";
const GLOBAL_HEADER_CACHE_TTL = 60 * 60 * 1000; // 1時間

async function getGlobalHeader() {
    let globalHeaderText;
    try {
        const cached = localStorage.getItem(GLOBAL_HEADER_CACHE_KEY);
        if (cached) {
            const { text, timestamp } = JSON.parse(cached);
            if (Date.now() - timestamp < GLOBAL_HEADER_CACHE_TTL) {
                globalHeaderText = text;
            }
        }
    } catch {
        // localStorageが利用不可またはキャッシュが壊れていた場合は無視してfetchに進む
        try { localStorage.removeItem(GLOBAL_HEADER_CACHE_KEY); } catch {}
    }

    if (!globalHeaderText) {
        document.getElementById("pc-global-items-wrapper").innerHTML = "<span class=\"loading loading-black\"></span>";
        document.getElementById("sp-global-items-wrapper").innerHTML = "<span class=\"loading loading-black\"></span>";
        let globalHeaderRes;
        try {
            globalHeaderRes = await fetch("https://global-header.imicom.workers.dev/");
            if (!globalHeaderRes.ok) {
                throw new Error(`HTTP error: ${globalHeaderRes.status}`);
            }
        } catch ( error ) {
            document.getElementById("pc-global-items-wrapper").innerHTML = "<p>界隈グローバルヘッダーエラー</p>";
            document.getElementById("sp-global-items-wrapper").innerHTML = "<p>界隈グローバルヘッダーエラー</p>";
            return;
        }
        globalHeaderText = await globalHeaderRes.text();
        try {
            localStorage.setItem(GLOBAL_HEADER_CACHE_KEY, JSON.stringify({ text: globalHeaderText, timestamp: Date.now() }));
        } catch {
            // ストレージ容量超過などは無視
        }
    }
    globalHeaderEle = stringToHTML(globalHeaderText)
    globalItemEles = Array.from(globalHeaderEle.getElementsByClassName("imiN_list")[0].children)
    .slice(1, -1)
    .map(itemEle => formatGlobalHeaderItem(itemEle));
    setGlobalHeader("pc");
    setGlobalHeader("sp");
}

function formatGlobalHeaderItem(itemEle) {
    const aTag = itemEle.closest('a');

    const pcOnly = itemEle.querySelector('span.pc_only');
    aTag.innerText = pcOnly ? pcOnly.innerText : itemEle.innerText.trim();

    return itemEle;
}

function setGlobalHeader(type) {
    var globalItemsWrapperEle = document.getElementById(`${type}-global-items-wrapper`);
    globalItemsWrapperEle.innerHTML = "";
    globalItemEles.forEach(globalItemEle => {
        globalItemsWrapperEle.appendChild(globalItemEle.cloneNode(true));
    });
    var imiNNews = globalHeaderEle.getElementsByClassName("imiN_news")[0].children[0].innerText;
    document.getElementById(`${type}-global-news`).innerText = imiNNews;
    var imiNNotice1 = globalHeaderEle.getElementsByClassName("imiN_notice")[0].children[0].innerHTML.replace("<br>", "")
    document.getElementsByClassName(`${type}-global-notice`)[0].innerText = imiNNotice1;
    var imiNNotice2 = globalHeaderEle.getElementsByClassName("imiN_notice")[0].children[1].innerHTML.replace("<br>", "")
    document.getElementsByClassName(`${type}-global-notice`)[1].innerText = imiNNotice2;
}

// #sp-menuの切り替え
var isSpMenuOpen = false;
document.getElementById("toggle-tab-bar").addEventListener("click", function () {
    const menuEle = document.getElementById("sp-menu");

    if (isSpMenuOpen) {
        menuEle.style.animation = "slideDown 0.3s forwards";
        menuEle.addEventListener("animationend", function hideMenu() {
            // 閉じるアニメーション中に再度開かれた場合は閉じない
            if (!isSpMenuOpen) {
                menuEle.style.display = "none";
            }
            menuEle.removeEventListener("animationend", hideMenu);
        });
        isSpMenuOpen = false;
    } else {
        menuEle.style.display = "flex";
        menuEle.style.animation = "slideUp 0.3s forwards";
        isSpMenuOpen = true;
    }
});

function hideSpMenu() {
    document.getElementById("sp-menu").style.display = "none";
    isSpMenuOpen = false;
}

document.body.addEventListener('click', (event) => {
    if (event.target.closest('#sp-menu')) {
        return;
    }

    if (event.target.closest('#toggle-tab-bar')) {
        return;
    }

    if (!isSpMenuOpen) {
        return;
    }

    hideSpMenu();
});

// PCレイアウトに切り替わったら#sp-menuを閉じる（#tab-barが非表示になり閉じられなくなるため）
window.matchMedia("(min-width: 961px)").addEventListener("change", (event) => {
    if (event.matches) {
        hideSpMenu();
    }
});


// CSRFの取得（csrftokenクッキーはHttpOnlyのため、ページ内の{% csrf_token %}から取得する）
async function getCSRF() {
    const csrfEle = document.querySelector('[name=csrfmiddlewaretoken]');
    return csrfEle ? csrfEle.value : undefined;
}

// クッキーの保存
function setCookie(name, json) {
    let expire = '';
    let period = '';
    cookies = name + '=' + JSON.stringify(json) + ';';
    cookies += 'path=/ ;';

    period = 360;        //保存日数
    expire = new Date();
    expire.setTime(expire.getTime() + 1000 * 3600 * 24 * period);
    expire.toUTCString();
    cookies += 'expires=' + expire + ';';

    document.cookie = cookies;
};

// クッキーの取得
function getCookie() {
    var cookieDict = {};
    var cookies = document.cookie.split("; ");
    
    if (document.cookie != '') cookies.forEach(function(cookie) {
        var parts = cookie.split("=");
        var name = decodeURIComponent(parts[0]);
        // Djangoはカンマ等を含む値を「"a\054b"」のように8進数でエスケープして保存するため、元の文字に戻す
        var value = decodeURIComponent(parts[1].replace(/"/g, '')).replace(/\\([0-7]{3})/g, (_, code) => String.fromCharCode(parseInt(code, 8)));
        cookieDict[name] = value;
    });
    
    return cookieDict;
}

// YouTubeのURLから動画IDを取得
function getYouTubeId(url) {
    const regex = /(?:https?:\/\/)?(?:www\.|m\.)?(?:youtube\.com\/(?:.*[?&]v=|shorts\/|live\/)|youtu\.be\/)([a-zA-Z0-9_-]{11})/;
    const match = url.match(regex);
    return match ? match[1] : null;
}

// YouTubeのURLから動画IDを取得
function formatYouTubeURL(url) {
    const youtube_id = getYouTubeId(url)
    if (!youtube_id) {
        return url;
    }

    return `https://youtu.be/${youtube_id}`
}

// チュートリアルトーストの表示
const TUTORIALS = {
    "youtube-url": "YouTubeのURLを入力してください。<br>「後で見る」を含むプレイリスト内の動画のURLでも大丈夫です。<br>無断転載された動画のURLの記載はお控えください。",
    "is-original": "オリジナル模倣曲・フリースタイル模倣曲の場合はチェックをつけてください。<br>例）<a href='https://youtu.be/XkIKM80-Znc' target='_blank'>∴∴∴∴</a> <a href='https://youtu.be/zDUvoKUOviQ' target='_blank'>天秤にかけて</a>",
    "is-deleted": "アクセスしても視聴できない場合にチェックしてください。<br>限定公開の場合はチェックする必要はありません。",
    "is-joke": "ネタに走っている曲の場合にチェックしてください。<br>ネタ曲かどうかの判断は個人の判断に任せます。",
    "is-inst": "歌詞の無い曲の場合にチェックしてください。<br>例）<a href='https://youtu.be/6-h8cW_Han8' target='_blank'>明日へ降る雨</a> <a href='https://youtu.be/2P62pozC9Zc' target='_blank'>またの御アクセスをお待ちしております。</a>",
    "is-subeana": "すべあな界隈曲の場合はチェックしてください。<br>すべあな界隈曲かどうかの判断は個人の判断に任せます。",
    "category": "動画の種類を選択してください。<br>曲以外を選択した場合、歌詞の入力は不要です。",
    "title": "タイトルを入力してください。<br>曲によっては複数のタイトルがある場合もあるので、その場合は一般的に知られているタイトルを入力することをオススメします。<span style='font-size: 10px'>将来的に曲の別名を入力できる機能を実装予定です。</span>",
    "authors": "作者やアーティスト名を入力してください。<br>複数のアーティストが関わっている場合はコンマ(,)で区切って入力してください。<br>複数の名義がある場合は、現在使われている名義・作者を入力してください。<span style='font-size: 10px'>将来的に名義に関する情報を入力できる機能を実装予定です。</span>",
    "url": "URLを入力してください。<br>半角コンマ(,)で区切ることで複数のURLを登録することができます。<br>転載動画のURLの記載はお控えください。",
    "imitate": "模倣元・オマージュ元・歌詞の引用元・アレンジ元の曲を入力してください。<br>全てあなたの所為です。の曲を選択するときは上部のボタンから、それ以外の曲を選択するときは下部の入力欄から検索することで選択できます。<br>入力欄に模倣元の曲のタイトルを入力してもヒットしない場合はまず、その曲の情報を登録してください。<br>模倣元は複数曲選択できます。",
    "lyrics": "歌詞を入力してください。<br>インスト曲やカテゴリが曲以外の場合は入力は不要です。<br>形式は特に決まっていませんが、できるだけMVと同じように記述してくれると助かります。",
    "is-draft": "下書きとして投稿したい場合はチェックしてください。<br>入力途中だけど投稿したいときに利用してください。<br>下書きした内容は誰でも閲覧できる状態になります。",
    "delete": "開発者に記事の削除依頼を送ります。<br>実際に削除の対応をするまでに時間がかかる場合があります。",
    "select": "詳細検索の選択肢である界隈曲の種類・ネタ曲・カテゴリ・並び替えの状態を保存します。保存しない場合、選択肢は上から、「全て表示」、「全て表示」、「指定なし」、「更新日が遅い順」になります。",
    "is_limited": "作者の要望により全て歌詞の所為です。上で、検索にヒットしない状態になっています。<br>YouTubeの限定公開とは別のものです。",
    "is_questionable": "界隈曲かどうか議論の余地があり、人それぞれ認識が異なる曲に表示されるタグです。",
    "unify-name": "この作者の名義を、選択した名義に統一します。<br>「以前の名称」と同じ名前で別の作者として登録されている曲も、選択した名義の作者にまとめられます。<br>曲の登録・編集時に「以前の名称」を入力すると、自動的に統一した名義に変換されて保存されます。"
}

function showTutorial(place) {
    const tutorial = TUTORIALS[place];
    showToast("info", tutorial);
}

// data-tutorial属性を持つ要素のクリックでチュートリアルを表示
document.addEventListener('click', (event) => {
    const tutorialEle = event.target.closest('[data-tutorial]');
    if (tutorialEle) {
        showTutorial(tutorialEle.dataset.tutorial);
    }
});

// 表示用のトーストURLクエリを削除
function deleteToastUrlQuery() {
    const url = new URL(window.location.href);
    let changed = false;
    for (const key of ['toast', 'name_unified', 'conflict', 'conflict_more']) {
        if (url.searchParams.has(key)) {
            url.searchParams.delete(key);
            changed = true;
        }
    }
    if (changed) {
        window.history.replaceState({}, '', url.toString());
    }
}

// BANされた編集者の操作が止められ、フォームのあったページに戻されたときのトースト（BannedEditorMiddleware、#1281）
// 文言はconstants.pyのBANNED_ERRORを、base.htmlのdata-banned-messageで受け取る
if (new URLSearchParams(window.location.search).get('toast') === 'banned') {
    showToast("error", document.body.dataset.bannedMessage);
    deleteToastUrlQuery();
}

// 重複曲情報のHTMLを生成（song_new/song_edit共通）
function makeSongInfoRowsHTML(songs) {
    return songs.map(song => {
        const songUrl = `${baseURL()}/songs/${song.id}`;
        return `song ID：<a href="${songUrl}" target="_blank">${song.id}</a><br>タイトル：${escapeHtml(song.title)}<br>作者：${escapeHtml(getAuthorText(song))}`;
    }).join('<br><br>');
}

// authorsフィールドから作者文字列を取得
function getAuthorText(song) {
    return song.authors && song.authors.length > 0
        ? song.authors.map(author => author.name).join(',')
        : '';
}

// 曲が未完成かどうか
function isLack(song) {
    if (!song.is_deleted && (!song.url || song.url.length === 0)) {
        return true;
    }

    // authorsで特殊作者を確認
    const hasSpecialAuthor = song.authors
        ? song.authors.some(author => author.id === 1)
        : false;

    if (!song.is_questionable && !song.is_original && song.is_subeana && song.category === "song" && song.imitates.length === 0 && !hasSpecialAuthor) {
        return true;
    }

    if (!song.is_questionable && !song.is_inst && song.lyrics === "" && song.category === "song") {
        return true;
    }

    return false;
}

// 自動スクロール
let timer = null;
function autoScroll(deley) {
    const htmlEle = document.documentElement || document.body;

    let scrollTop = htmlEle.scrollTop;

    timer = setInterval(() => {
        scrollTop += 1;
        htmlEle.scrollTop = scrollTop;

        // スクロールが末尾に到達したら停止
        if (htmlEle.scrollTop + window.innerHeight >= htmlEle.scrollHeight) {
            clearInterval(timer);
        }
    }, deley);
}

// 読み込み時の実行
window.onload = function() {
    getGlobalHeader();
    applyDefokoLogo();
}

// 10000分の1の確率でヘッダーロゴをデフォ子に変更
function applyDefokoLogo() {
    if (Math.random() < 1 / 10000) {
        var img = document.getElementById('header-logo-img');
        if (!img) return;
        img.src = baseURL() + "/static/subekashi/image/defoko20260205.gif";
        img.alt = "デフォ子";
        img.style.height = "60px";
        img.removeAttribute('width');
    }
}
