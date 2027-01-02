// 検索フォーム（components/search_form.html）の操作。検索画面とトップ画面の検索で共通
// 関数・定数はページのJS（songs.js・top.js）から使うため、ページのJSより先に読み込む
// ページのJSでは、ここにある関数と同じ名前の関数を定義しない
// base.jsのgetCookie・getSongGuessersを使う。また、ページのJSでsongGuesserClick・categoryClickを定義する（base.jsのクリックのイベントから呼ばれる）
var songGuesserController;
// プレラ（#1064）は選択肢から選ぶため、selectも含める
const FORM_QUERIES = '#search-forms input, #search-forms select';
const CATEGORY_QUERIES = '#search-form-category input[type="radio"]';

// サーバーが表示した順から入れ替わって見えないよう、ページの読み込みを待たずに★タブのフォームを並べる
arrangeCustomSearchForms();

window.addEventListener('DOMContentLoaded', function () {
    // 画面幅の変更やフォントの読み込みでラジオボタンの行数が変わった場合に、全て表示するボタンの表示と下端のぼかしを更新する
    // ボタンの表示が遅れて切り替わらないよう、loadを待たずに監視する
    new ResizeObserver(() => {
        updateSearchFormRadiosToggle();
        updateSearchFormRadiosScrollEnd();
    }).observe(document.getElementById("search-form-radios"));

    document.getElementById("imitate").addEventListener("input", renderSongGuesser);
});

// フォームの選択をcookie・ブラウザが復元した状態に合わせ、操作のイベントを登録する
// ページのJSのloadで、フォームの値を使う処理（検索・バッジの表示）より先に呼ぶ
// preventScrollがtrueの場合は、入力欄を選択してもスクロールしない（トップ画面で初心者向け案内を表示している場合）
// canFocus(入力欄)がfalseの場合は、入力欄を選択しない（トップ画面で検索を下の方に並べた場合）
function initSearchForm(preventScroll = false, canFocus = () => true) {
    restoreFormValuesFromCookies();
    syncSearchForm();
    focusSearchForm(preventScroll, canFocus);
    document.getElementById("search-form-radios").addEventListener('scroll', updateSearchFormRadiosScrollEnd);

    document.querySelectorAll('input[name="search-form"]').forEach((radioEle) => {
        radioEle.addEventListener('change', () => {
            showSearchForm(radioEle.value);
            // 別のタブの設定画面で★タブの項目を変えた場合に、★タブの案内とバッジも合わせる
            renderFilterStatus();
            // キーボードでラジオボタンを選択している場合は、続けて選択できるようフォーカスを移さない
            if (!radioEle.matches(':focus-visible')) {
                focusSearchForm();
            }
            setSearchFormRadiosExpanded(false);
            scrollToSearchFormRadio(radioEle.value, "smooth");
        });
    });

    document.getElementById("search-form-radios-toggle").addEventListener('click', () => {
        const isExpanded = !document.getElementById("search-form-radios").classList.contains("expanded");
        setSearchFormRadiosExpanded(isExpanded);
        if (!isExpanded) {
            scrollToSearchFormRadio(getSearchFormName(), "auto");
        }
    });
}

window.addEventListener('pageshow', function (event) {
    if (event.persisted) {
        restoreFormValuesFromCookies();
        syncSearchForm();
        renderFilterStatus();
    }
});

// 選択されているフォームのラジオボタンの値（テンプレートで必ず1つ選択されるが、選択されていない場合は★タブとする）
function getSearchFormName() {
    const radioEle = document.querySelector('input[name="search-form"]:checked');
    return radioEle ? radioEle.value : "custom";
}

// ★タブに表示するフォーム（設定画面で選んだ順、#1349）
function getCustomSearchForms() {
    // 全ての項目を外して保存した場合（空の値）と区別するため、cookieが無い場合のみ初期の項目にする
    const defaultForms = JSON.parse(document.getElementById("default-custom-forms").textContent);
    const formNames = (getCookie()['search_custom_forms'] ?? defaultForms).split(",");
    return [...new Set(formNames)].filter((formName) => formName !== "custom" && document.getElementById(`search-form-${formName}`));
}

// ★タブのフォームを設定した順に並べ、並べたフォームを返す
function arrangeCustomSearchForms() {
    const formNames = getCustomSearchForms();
    const customFormEle = document.getElementById("search-form-custom");
    formNames.forEach((formName) => customFormEle.before(document.getElementById(`search-form-${formName}`)));
    document.getElementById("custom-empty-info").hidden = formNames.length > 0;
    return formNames;
}

// 選択されているラジオボタンのフォームを表示する
// ブラウザバック時はブラウザがラジオボタンの選択状態を復元するため、サーバーが表示したフォームとずれないようにする
function syncSearchForm() {
    const searchFormName = getSearchFormName();
    showSearchForm(searchFormName);
    scrollToSearchFormRadio(searchFormName, "auto");
    updateSearchFormRadiosScrollEnd();
}

// 他のページからブラウザバックしたとき、cookie formの内容をcookieの値に反映する
function restoreFormValuesFromCookies() {
    const cookies = getCookie();
    const isSavedSelect = cookies['is_saved_select'] || 'on';

    // is_saved_selectがoffの場合はcookieから復元しない
    if (isSavedSelect === 'off') {
        return;
    }

    // URLクエリで明示的に指定されている項目は、そちらを優先しcookieでの上書きは行わない
    const urlParams = new URLSearchParams(window.location.search);

    const cookieFormMappings = [
        { cookieName: 'search_songrange', filter: 'songrange', queryKeys: ['songrange', 'is_subeana'] },
        { cookieName: 'search_jokerange', filter: 'jokerange', queryKeys: ['jokerange', 'is_joke'] },
        { cookieName: 'search_sort', filter: 'sort', queryKeys: ['sort'] }
    ];

    cookieFormMappings.forEach(({ cookieName, filter, queryKeys }) => {
        if (queryKeys.some((key) => urlParams.has(key))) {
            return;
        }

        const cookieValue = cookies[cookieName];
        if (cookieValue) {
            setFormValue(filter, cookieValue);
        }
    });

    // カテゴリは複数のカテゴリの選択を1つのcookieに保存しているため、カテゴリごとに選択を戻す（保存した選択が空の場合は全て指定なし、#423）
    const savedCategorys = cookies['search_categorys'];
    if (!urlParams.has('categorys') && savedCategorys !== undefined) {
        const categorys = savedCategorys.split(",");
        document.querySelectorAll(CATEGORY_QUERIES).forEach((radioEle) => {
            const category = radioEle.name.replace("category_", "");
            const value = categorys.includes(category) ? "True" : categorys.includes(`~${category}`) ? "False" : "";
            radioEle.checked = radioEle.value === value;
        });
    }
}

// フィルタの値に該当するラジオボタンを選択する
function setFormValue(filter, value) {
    const radioEle = Array.from(document.querySelectorAll(FORM_QUERIES)).find((ele) => ele.name === filter && ele.value === value);
    if (radioEle) {
        radioEle.checked = true;
    }
}

// ラジオボタンで選択されたフォームのみを表示する。★タブでは、設定画面で選んだフォームをまとめて表示する
function showSearchForm(formName) {
    // 別のタブや戻る前の画面で設定を変更した場合もあるため、★タブを表示するたびにcookieの値で並べる
    const formNames = formName === "custom" ? [...arrangeCustomSearchForms(), "custom"] : [formName];
    document.querySelectorAll(".search-form").forEach((searchFormEle) => {
        searchFormEle.hidden = !formNames.includes(searchFormEle.id.replace("search-form-", ""));
    });
}

// 一部の行を隠しているラジオボタンを全て表示する
function setSearchFormRadiosExpanded(isExpanded) {
    document.getElementById("search-form-radios").classList.toggle("expanded", isExpanded);
    const toggleEle = document.getElementById("search-form-radios-toggle");
    toggleEle.setAttribute("aria-expanded", isExpanded);
    toggleEle.querySelector("i").className = isExpanded ? "fas fa-angle-up" : "fas fa-angle-down";
    toggleEle.querySelector("span").textContent = isExpanded ? "閉じる" : "全て表示";
    updateSearchFormRadiosScrollEnd();
}

// ラジオボタンが縦にはみ出る場合のみ、全て表示するボタンを表示する
// 展開中ははみ出るかどうかを判定できないため、一時的に折りたたんだ状態にして判定する
function updateSearchFormRadiosToggle() {
    const radiosEle = document.getElementById("search-form-radios");
    const isExpanded = radiosEle.classList.contains("expanded");
    radiosEle.classList.remove("expanded");
    const isOverflow = radiosEle.scrollHeight > radiosEle.clientHeight + 1;
    radiosEle.classList.toggle("expanded", isExpanded);
    document.getElementById("search-form-radios-toggle").hidden = !isOverflow;
}

// 一番下までスクロールした場合は下端のぼかしを外す
function updateSearchFormRadiosScrollEnd() {
    const radiosEle = document.getElementById("search-form-radios");
    const isScrollEnd = radiosEle.scrollTop + radiosEle.clientHeight >= radiosEle.scrollHeight - 1;
    radiosEle.classList.toggle("scroll-end", isScrollEnd);
}

// 選択したラジオボタンが隠れている行にある場合、その行が先頭に来るようにスクロールする
function scrollToSearchFormRadio(formName, behavior) {
    const radiosEle = document.getElementById("search-form-radios");
    const labelRect = document.querySelector(`label[for="search-form-radio-${formName}"]`).getBoundingClientRect();
    const radiosRect = radiosEle.getBoundingClientRect();
    const paddingTop = parseFloat(getComputedStyle(radiosEle).paddingTop);
    const isVisible = labelRect.top >= radiosRect.top + paddingTop - 0.5 && labelRect.bottom <= radiosRect.bottom + 0.5;
    if (!isVisible) {
        radiosEle.scrollBy({ top: labelRect.top - radiosRect.top - paddingTop, behavior });
    }
}

// PCの場合のみ、表示したフォームの最初のテキスト入力欄を選択する
// ★タブでは、下の方の入力欄までスクロールしないよう、一番上のフォームに入力欄がある場合のみ選択する
function focusSearchForm(preventScroll = false, canFocus = () => true) {
    const isPC = window.innerWidth > 960;
    if (!isPC) {
        return;
    }

    const textEle = document.querySelector('.search-form:not([hidden])')?.querySelector('input[type=text]');
    if (textEle && canFocus(textEle)) {
        textEle.focus({ preventScroll });
    }
}

function renderSongGuesser() {
    // 以前のリクエストが存在する場合、そのリクエストをキャンセルする
    if (songGuesserController) {
        songGuesserController.abort();
    }

    songGuesserController = new AbortController();
    const imitateTitle = document.getElementById("imitate").value;
    getSongGuessers(imitateTitle, "song-guesser", songGuesserController.signal, renderSongGuesser);
}

function songrangeToQuery(songrange) {
    if (songrange == "subeana") {
        return { "is_subeana": true };
    } else if (songrange == "xx") {
        return { "is_subeana": false };
    };
    return {};
}

function isjokeToQuery(isjoke) {
    if (isjoke == "only") {
        return { "is_joke": true };
    } else if (isjoke == "off") {
        return { "is_joke": false };
    };
    return {};
}

function cleanQuery(query) {
    Object.keys(query).forEach(key => {
        if (query[key] === "") {
            delete query[key];
        }
    })

    return query;
}

// フォームの値をクエリに変換する
// 選択されているラジオボタンは、radioToQuery(ラジオボタン)が返すクエリに変換する（検索画面とトップ画面で変換が異なるため）
function collectFormQuery(radioToQuery) {
    let query = {};
    const mediatypes = [];
    for (const formEle of document.querySelectorAll(FORM_QUERIES)) {
        if (formEle.id.startsWith("media-")) {
            if (formEle.checked) {
                mediatypes.push(formEle.id.split("-")[1]);
            }
            continue;
        }
        // カテゴリのラジオボタンは、まとめてcategorysのクエリにする
        if (formEle.name.startsWith("category_")) {
            continue;
        }
        if (formEle.type == "radio") {
            if (formEle.checked) {
                query = { ...query, ...radioToQuery(formEle) };
            }
            continue;
        }
        query[formEle.name] = formEle.value;
    }
    query.mediatypes = mediatypes.join(",");
    query.categorys = getCategorysQuery();
    query = cleanQuery(query);
    return query;
}

// カテゴリのラジオボタンの選択を、categorysのクエリ（カンマ区切りで、「以外」のカテゴリは先頭に~を付ける）に変換する
function getCategorysQuery() {
    return Array.from(document.querySelectorAll(CATEGORY_QUERIES))
        .filter((radioEle) => radioEle.checked && radioEle.value)
        .map((radioEle) => (radioEle.value === "True" ? "" : "~") + radioEle.name.replace("category_", ""))
        .join(",");
}

// フォームの値を曲のAPI（html/song_cards）のクエリに変換する
function formToQuery() {
    return collectFormQuery((radioEle) => {
        if (radioEle.name == "songrange") {
            return songrangeToQuery(radioEle.value);
        }
        if (radioEle.name == "jokerange") {
            return isjokeToQuery(radioEle.value);
        }
        return { [radioEle.name]: radioEle.value };
    });
}

// フォームの値がデフォルト値から変更されているか
function isFilteredForm(formEle) {
    if (formEle.type == "checkbox") {
        return formEle.checked;
    }
    // ラジオボタンはデフォルト値(data-default、指定なし)以外が選択されているか
    if (formEle.type == "radio") {
        return formEle.checked && !formEle.hasAttribute("data-default");
    }
    return formEle.value !== "";
}

// 以下の3つの判定と、フィルタの案内（getOverrides・songs.jsのrenderSearchInfo）の条件は、
// lib/song_filterset.pyのSongFilter.qs・filter_queryset、lib/query_utils.pyのhas_*_filter_or_sort / has_upload_time_sortと揃える
function hasViewFilterOrSort(query) {
    return "view_lte" in query || ["view", "-view"].includes(query.sort);
}

function hasLikeFilterOrSort(query) {
    return "like_lte" in query || ["like", "-like"].includes(query.sort);
}

function hasUploadTimeSort(query) {
    return ["upload_time", "-upload_time"].includes(query.sort);
}

// YouTube関連のフィルタ/並び替えや年表掲載のフィルタによって自動で適用されるフィルタの案内ごとに、表示する条件を満たすかを返す
function getOverrides(query) {
    // YouTube関連のフィルタ・並び替え（lib/query_utils.pyのYOUTUBE_FILTERS・YOUTUBE_SORTS）
    const youtubeQueries = JSON.parse(document.getElementById("youtube-queries").textContent);
    return {
        "media": (youtubeQueries.filters.some((key) => key in query) || youtubeQueries.sorts.includes(query.sort)) && !("mediatypes" in query),
        "view": hasViewFilterOrSort(query) && !("view_gte" in query),
        "like": hasLikeFilterOrSort(query) && !("like_gte" in query),
        "upload-time": hasUploadTimeSort(query),
        // 年表掲載のフィルタはすべあな界隈曲に絞り込むため、年表掲載と界隈曲の種類の両方のフォームで案内する
        "timeline": "is_on_timeline" in query,
        "subeana": "is_on_timeline" in query,
    };
}

function renderOverrideInfos(query) {
    // ★タブでは、★タブに表示している項目の値だけで条件を満たす案内のみ表示する（#1423）
    const customForms = getCustomSearchForms();
    const customQuery = Object.fromEntries(Object.entries(query).filter(([key]) =>
        customForms.some((formName) => document.querySelector(`#search-form-${formName} [name="${CSS.escape(key)}"]`))
    ));
    const customOverrides = getOverrides(customQuery);

    for (const [name, isOverridden] of Object.entries(getOverrides(query))) {
        const infoEle = document.getElementById(`${name}-override-info`);
        infoEle.hidden = !isOverridden;
        // 他のタブでは表示するため、hiddenではなくクラスを付けてCSSで隠す
        infoEle.classList.toggle("custom-unrelated", !customOverrides[name]);
    }
}

// フィルタが有効なフォームのラジオボタンにバッジを表示する（並び替えは除く）
function renderFilterStatus() {
    renderOverrideInfos(formToQuery());

    const customForms = getCustomSearchForms();
    // ★タブのバッジは、★タブに表示するフォームのいずれかでフィルタが有効な場合に表示する
    let isCustomFiltered = false;
    document.querySelectorAll(".search-form:not(#search-form-sort, #search-form-custom)").forEach((searchFormEle) => {
        const hasFilteredInput = Array.from(searchFormEle.querySelectorAll('input, select')).some(isFilteredForm);
        const shownInfoEles = Array.from(searchFormEle.querySelectorAll('.override-info')).filter((infoEle) => !infoEle.hidden);
        const formName = searchFormEle.id.replace("search-form-", "");
        document.querySelector(`label[for="search-form-radio-${formName}"]`).classList.toggle("filtered", hasFilteredInput || shownInfoEles.length > 0);
        // ★タブで隠す案内は、★タブのバッジの判定に含めない
        const isFilteredInCustom = hasFilteredInput || shownInfoEles.some((infoEle) => !infoEle.classList.contains("custom-unrelated"));
        isCustomFiltered = isCustomFiltered || (isFilteredInCustom && customForms.includes(formName));
    });
    document.querySelector('label[for="search-form-radio-custom"]').classList.toggle("filtered", isCustomFiltered);
}

// queryからURLクエリの文字列に変換 例：{"hoge":1, "isok": true}なら"?hoge=1&isok=True}"
function toQueryString(query) {
    const params = Object.entries(query)
        .map(([key, value]) => `${encodeURIComponent(key)}=${encodeURIComponent(value)}`)
        .join('&');
    return params ? `?${params}` : '';
}
