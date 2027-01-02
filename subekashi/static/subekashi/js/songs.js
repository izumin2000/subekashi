// フォームの切り替え等はsearch_form.jsで行う
var page = 1;
const COOKIE_FORMS = ["songrange", "jokerange", "sort"];
// 「〜が有効です」に表示するフィルタの名前（キーはhtml/song_cardsのクエリで、この順に表示する）
// フィルタを追加するときに、フォームのnameがキーと異なる場合は、✕で消せるようgetFilterFormQueriesにも追加する
const FILTER_LABELS = {
    title: "タイトル",
    author: "作者",
    lyrics: "歌詞",
    url: "URL",
    imitate: "模倣元",
    view_gte: "再生回数/以上",
    view_lte: "再生回数/以下",
    like_gte: "高評価数/以上",
    like_lte: "高評価数/以下",
    upload_time_gte: "投稿日/以降",
    upload_time_lte: "投稿日/以前",
    is_subeana: "すべあな界隈曲",
    is_joke: "ネタ曲",
    mediatypes: "メディア",
    categorys: "カテゴリ",
    prush: "プレラ",
    is_on_timeline: "年表掲載",
    is_lack: "未完成",
    is_draft: "下書き",
    is_original: "オリジナル模倣曲",
    is_inst: "インスト曲",
    is_deleted: "非公開/削除済み",
    is_questionable: "界隈曲?",
    is_special: "スペシャルデザイン",
    is_collab: "合作",
};

window.addEventListener('load', async function () {
    initSearchForm();
    renderSearch();

    document.querySelectorAll(FORM_QUERIES).forEach((formEle) => {
        formEle.addEventListener('change', async () => {
            // is_saved_selectがonの場合のみcookieに保存
            const cookies = getCookie();
            const isSavedSelect = cookies['is_saved_select'] || 'on';
            if (isSavedSelect === 'on') {
                if (COOKIE_FORMS.includes(formEle.name)) {
                    await saveCookieToBackend(formEle.name, formEle.value);
                } else if (formEle.name.startsWith("category_")) {
                    // カテゴリは、全てのカテゴリの選択をまとめて保存する（#423）
                    await saveCookieToBackend("categorys", getCategorysQuery());
                }
            }
            renderSearch();
        });
    });
});

// cookie formの内容をバックエンドに伝える
async function saveCookieToBackend(name, value) {
    const url = `${baseURL()}/songs/`;
    const csrfToken = await getCSRF();
    const formData = new FormData();
    formData.append(name, value);

    await fetch(url, {
        method: 'POST',
        headers: {
            'X-CSRFToken': csrfToken
        },
        body: formData,
        cache: 'no-cache',
        credentials: 'same-origin'
    }).catch(() => {});
}

document.getElementById("search-button").addEventListener("click", renderSearch);

function songGuesserClick(id) {
    imitateEle = document.getElementById("imitate");
    imitateEle.value = "";

    renderSongGuesser();
    imitateEle.value = id;
    renderSearch();
}

function categoryClick(song) {
    imitateEle = document.getElementById("imitate");
    imitateEle.value = song.id;
    renderSearch();
}

// 有効なフィルタの案内と、検索結果との区切り線を表示する
function renderSearchInfo(query) {
    const infoEles = [];
    const addInfo = (...contents) => {
        const infoEle = document.createElement("p");
        infoEle.className = "search-info";
        infoEle.append(...contents);
        infoEles.push(infoEle);
    };

    // 空の値はcleanQueryで除かれている。falseは「以外」の指定のため、値の真偽は見ない
    const activeKeys = Object.keys(FILTER_LABELS).filter((key) => key in query);
    if (activeKeys.length) {
        addInfo(...activeKeys.map((key) => createFilterEle(key, getFilterValue(key, query))), "が有効です");
    }
    if (hasViewFilterOrSort(query)) {
        addInfo("再生数が1回以上の曲を表示しています");
    }
    if (hasLikeFilterOrSort(query)) {
        addInfo("高評価数が1以上の曲を表示しています");
    }
    if (hasUploadTimeSort(query)) {
        addInfo("YouTubeの曲を表示しています");
    }
    // 年表掲載のフィルタはすべあな界隈曲に絞り込むため
    if ("is_on_timeline" in query) {
        addInfo("すべあな界隈曲を表示しています");
    }

    if (infoEles.length) {
        infoEles.push(document.createElement("hr"));
    }
    document.getElementById("search-info").replaceChildren(...infoEles);
}

// 有効なフィルタの名前と現在の値、そのフィルタを消す✕ボタン
function createFilterEle(key, value) {
    const label = FILTER_LABELS[key];

    const removeEle = document.createElement("button");
    removeEle.type = "button";
    removeEle.className = "search-filter-remove";
    removeEle.setAttribute("aria-label", `${label}の条件を消す`);
    removeEle.appendChild(stringToHTML(`<i class="fas fa-times" aria-hidden="true"></i>`));
    // 入力欄からフォーカスが移るとchangeで案内が作り直されてクリックできないため、フォーカスを移さない
    removeEle.addEventListener("mousedown", (event) => event.preventDefault());
    removeEle.addEventListener("click", () => removeFilter(key));

    const filterEle = document.createElement("span");
    filterEle.className = "search-filter";
    // 値は入力値を含むため、HTMLとして解釈させない
    filterEle.textContent = `${label}: ${value}`;
    filterEle.appendChild(removeEle);
    return filterEle;
}

// フィルタを指定していない状態に戻し、フォームを操作した場合と同じく保存・再検索する
function removeFilter(key) {
    const formEles = Array.from(document.querySelectorAll(getFilterFormQueries(key)));
    if (!formEles.length) {
        console.error(`${key}のフォームがありません`);
        return;
    }
    formEles.forEach((formEle) => {
        if (formEle.type === "checkbox") {
            formEle.checked = false;
        } else if (formEle.type === "radio") {
            formEle.checked = formEle.hasAttribute("data-default");
        } else {
            formEle.value = "";
        }
    });
    if (key === "imitate") {
        renderSongGuesser();
    }
    // cookieにはchangeが発生した要素の値を保存するため、ラジオボタンは選択した要素で発生させる
    (formEles.find((formEle) => formEle.checked) ?? formEles[0]).dispatchEvent(new Event("change", { bubbles: true }));
}

// 案内に表示するフィルタの現在の値。チェックボックスとラジオボタンは、フォームに表示している名前にする
function getFilterValue(key, query) {
    const checkedEles = Array.from(document.querySelectorAll(getFilterFormQueries(key))).filter((formEle) => formEle.checked);
    // 表示名の要素が無い場合も、検索が止まらないように代わりの値を返す
    const getText = (ele, fallback) => ele?.textContent.trim() ?? fallback;
    if (key === "categorys") {
        return checkedEles.filter((radioEle) => radioEle.value)
            .map((radioEle) => getText(radioEle.closest(".radio-col")?.querySelector(".radio-col-label"), radioEle.name.replace("category_", ""))
                + getText(radioEle.labels[0], radioEle.value))
            .join("・");
    }
    // 入力欄と選択欄は、クエリの値をそのまま表示する
    return checkedEles.length ? checkedEles.map((formEle) => getText(formEle.labels[0], formEle.value)).join("・") : query[key];
}

// FILTER_LABELSのキーに対応するフォームの要素のセレクタ
function getFilterFormQueries(key) {
    if (key === "mediatypes") {
        return '#search-forms input[id^="media-"]';
    }
    if (key === "categorys") {
        return CATEGORY_QUERIES;
    }
    const formNames = { is_subeana: "songrange", is_joke: "jokerange" };
    return `#search-forms [name="${formNames[key] ?? key}"]`;
}

var SearchController, songCardsEle;
function renderSearch() {
    if (SearchController) {
        SearchController.abort();
    }

    renderFilterStatus();
    renderSearchInfo(formToQuery());

    page = 1;
    songCardsEle = document.getElementById("song-cards");
    while (songCardsEle.firstChild) {
        songCardsEle.removeChild(songCardsEle.firstChild);
    }

    loadingEle = stringToHTML(`<span class="loading"></span>`);
    songCardsEle.appendChild(loadingEle);

    SearchController = new AbortController();
    search(SearchController.signal, page);
}

async function getsongCards(query) {
    try {
        query["is_limited"] = "False";
        const songCards = await exponentialBackoff(`html/song_cards${toQueryString(query)}`, "search", renderSearch);
        return songCards;
    } catch(error) {
        return error;
    }
}

async function search(signal, page) {
    query = formToQuery();
    query["page"] = page;

    const songCards = await getsongCards(query);

    if (page == 1) {
        loadingEle.remove();
    }

    if (!songCards) {
        loadingEle = stringToHTML(`<span class="loading"></span>`);
        songCardsEle.appendChild(loadingEle);
        return;
    }

    for (let songCard of songCards) {
        if (signal.aborted) {
            return;
        };

        let songCardEle = stringToHTML(songCard);
        // 検索できなかった場合は、フィルタの案内を消してエラーのみ表示する（2ページ目以降は、表示中の結果の案内を残す）
        if (page == 1 && songCardEle.classList.contains("error")) {
            document.getElementById("search-info").replaceChildren();
        }
        songCardsEle.appendChild(songCardEle);
        await sleep(0.05);
    }

    const loadingElement = document.getElementById('next-page-loading');
    if (loadingElement) {
        observer.observe(loadingElement);
    }
}

// #next-page-loadingが映ったら次のページを表示
const observer = new IntersectionObserver((entries, observer) => {
    entries.forEach(entry => {
        if (entry.isIntersecting) {
            paging();
        }
    })
}, { threshold: 1.0 })

// 2ページ目以降を表示
function paging() {
    page++;
    document.getElementById("next-page-loading").remove();
    search(SearchController.signal, page);
}
