// 検索の表示設定が「全て表示」の場合（top.htmlのisShownAllSearch）は、検索画面と同じフォームを表示する
// その場合のみtop.htmlでsearch_form.jsをこのファイルより先に読み込み、FORM_QUERIES・initSearchForm・collectFormQuery・renderFilterStatus・toQueryString・renderSongGuesserを使う
const keywordElement = document.getElementById("keyword");
const isPC = window.innerWidth > 960; 
const guideEle = document.getElementById('guide');
// 初心者向け案内を表示している場合は、案内が画面の上から外れないように、入力欄を選択してもスクロールしない
const preventFocusScroll = Boolean(guideEle);
// 検索を下の方に並べた場合（#1421）に画面がスクロールしないよう、最初の画面（初心者向け案内を除く）に収まる入力欄のみ選択する
const isInFirstScreen = (ele) => ele.getBoundingClientRect().bottom + window.scrollY - (guideEle?.offsetHeight ?? 0) <= window.innerHeight;
if (isShownAllSearch) {
    window.addEventListener('load', function () {
        initSearchForm(preventFocusScroll, isInFirstScreen);
        renderFilterStatus();
        document.querySelectorAll(FORM_QUERIES).forEach((formEle) => {
            formEle.addEventListener('change', renderFilterStatus);
        });
    });

    // 入力したフィルタで検索画面を開く
    document.getElementById("search-form").addEventListener('submit', (event) => {
        event.preventDefault();
        location.href = event.target.action + toQueryString(formToSongsQuery());
    });
}

// 曲の一覧（新着・投稿予定・未完成）は、画面を表示してからAPIで取得する（#1345）
const topSongsSectionEles = document.querySelectorAll('[data-top-songs]');
if (topSongsSectionEles.length) {
    renderTopSongs();
}

async function renderTopSongs() {
    let topSongs;
    try {
        topSongs = await exponentialBackoff('html/top_songs', 'topSongs', renderTopSongs);
        // 直前の呼び出しから間が無い場合はundefinedが返り、後でrenderTopSongsが呼び直される
        if (!topSongs) return;
    } catch (error) {
        console.error(error);
    }

    topSongsSectionEles.forEach((sectionEle) => {
        const songsEle = sectionEle.querySelector('.top-songs');
        songsEle.classList.remove('is-loading');
        if (!topSongs) {
            songsEle.innerHTML = '<p class="error">曲の取得に失敗しました。ページを再読み込みしてください。</p>';
            return;
        }

        const songCards = topSongs[sectionEle.dataset.topSongs] ?? [];
        // 画面の表示後に対象の曲が無くなった場合は、見出しごと消す
        if (songCards.length) {
            // カードは検索画面（song_cards）と同じ、サーバーでエスケープして組み立てたHTML
            songsEle.innerHTML = songCards.join('');
        } else {
            sectionEle.remove();
        }
    });
}

// フォームの値を検索画面のURLクエリに変換する
// ラジオボタンは表示時から選択を変更した場合のみ含める（並び替え・界隈曲・ネタ曲は表示時にcookieの値が選択されており、含めなくても検索画面で同じ値が選択されるため）
function formToSongsQuery() {
    return collectFormQuery((radioEle) => radioEle.defaultChecked ? {} : { [radioEle.name]: radioEle.value });
}

function songGuesserClick(id) {
    const imitateEle = document.getElementById("imitate");
    imitateEle.value = "";

    renderSongGuesser();
    imitateEle.value = id;
    renderFilterStatus();
}

function categoryClick(song) {
    document.getElementById("imitate").value = song.id;
    renderFilterStatus();
}

// 初心者向け案内を「表示しない」ボタンで閉じたら、次から表示しない（設定画面の「初心者向け案内の表示」で再び表示できる）
// cookieの属性は、設定画面で保存するcookie（SaveSettingsView）と揃える
if (guideEle) {
    const guideCookieAge = Number(guideEle.dataset.cookieAge);
    document.getElementById('guide-close').addEventListener('click', () => {
        document.cookie = `is_shown_guide=off; path=/; max-age=${guideCookieAge}; samesite=lax`;
        guideEle.remove();
    });

    if (!window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
        waitForGuideFont().then(() => fadeInGuideRows(guideEle));
    }
}

// 説明文の行の分かれ方はフォントで変わるため、フォントの読み込みを待つ
// フォント（約3MB）の読み込みが遅い場合に文字を隠したままにしないよう、待つのは1sまでにする
function waitForGuideFont() {
    const GUIDE_FONT_TIMEOUT = 1000;
    const timeout = new Promise((resolve) => setTimeout(resolve, GUIDE_FONT_TIMEOUT));
    return Promise.race([document.fonts.ready, timeout]);
}

// 初心者向け案内の説明文を、表示された1行ごとに0.1sずつ遅らせて下からフェードインする（top.cssの.guide-row）
function fadeInGuideRows(guideEle) {
    const lineEles = Array.from(guideEle.querySelectorAll('.guide-line'));
    // top.jsの読み込みが遅く、top.cssのフォールバック（3s後にまとめて表示）で表示済みの場合は、消して表示し直さない
    if (!lineEles.length || lineEles.some((lineEle) => getComputedStyle(lineEle).opacity !== '0')) {
        return;
    }

    // 書き換えるたびにレイアウトを計算し直さないように、全ての行の位置を調べてから書き換える
    const guideLines = lineEles.map((lineEle) => ({ lineEle, text: lineEle.textContent, rows: splitIntoRows(lineEle) }));
    const rowEles = guideLines.flatMap(({ lineEle, rows }) => {
        const lineRowEles = rows.map((row) => {
            const rowEle = document.createElement('span');
            rowEle.className = 'guide-row';
            rowEle.textContent = row;
            return rowEle;
        });
        lineEle.replaceChildren(...lineRowEles);
        lineEle.classList.add('is-split');
        return lineRowEles;
    });
    if (!rowEles.length) {
        return;
    }

    rowEles.forEach((rowEle, index) => {
        rowEle.style.animationDelay = `${index * 0.1}s`;
    });

    // 表示し終えたら行に分ける前の文字に戻し、画面の幅を変えたときに折り返し直せるようにする
    rowEles.at(-1).addEventListener('animationend', () => {
        guideLines.forEach(({ lineEle, text }) => {
            lineEle.textContent = text;
        });
    }, { once: true });
}

// 要素の文字を、表示された1行ごとの文字列に分ける
// 要素を書き換えずにRangeで1文字ずつの位置を調べるため、レイアウトの計算は1回で済む
function splitIntoRows(ele) {
    const textNode = ele.firstChild;
    if (!(textNode instanceof Text)) {
        return [ele.textContent];
    }

    const range = document.createRange();
    const rows = [];
    let rowTop = null;
    let offset = 0;
    for (const char of textNode.data) {
        range.setStart(textNode, offset);
        range.setEnd(textNode, offset + char.length);
        const rect = range.getBoundingClientRect();
        // 同じ行の文字は上端が揃う。行の高さより文字の高さが大きいフォントもあるため、文字の高さの半分より下がったら次の行とする
        if (rowTop === null || rect.top - rowTop > rect.height / 2) {
            rows.push('');
            rowTop = rect.top;
        }
        rows[rows.length - 1] += char;
        offset += char.length;
    }
    return rows;
}

// ニュースの「1つずつ表示」
// setTimeout・setIntervalは非表示のタブで間引かれ、切り替えとアニメーションの順番が崩れるため、requestAnimationFrameで経過時間を数えて切り替える
const newsDisplayEle = document.getElementById('single-news-display');
if (newsDisplayEle) {
    // 前のニュースが上に消え始めてから、次のニュースを下から表示し終えるまでの時間（top.cssのtransitionと合わせる）
    const NEWS_ENTER_DURATION = 2000;
    // 下から表示し終えてから、上に消え始めるまでの時間
    const NEWS_SHOWN_DURATION = 8000;
    const newsEles = Array.from(newsDisplayEle.children);
    const newsDotsEle = document.getElementById('single-news-dots');
    let currentIndex = -1;
    let elapsed = 0;
    let lastTime = null;

    // ニュースが1つの場合は切り替えないため、ボタンを表示しない
    const newsDotEles = newsEles.length > 1 ? newsEles.map((_, index) => {
        const newsDotEle = document.createElement('button');
        newsDotEle.type = 'button';
        newsDotEle.setAttribute('aria-label', `${index + 1}つ目のニュースを表示`);
        newsDotEle.addEventListener('click', () => showNews(index));
        newsDotsEle.appendChild(newsDotEle);
        return newsDotEle;
    }) : [];

    function showNews(index) {
        if (index === currentIndex) return;

        const prevNewsEle = newsEles[currentIndex];
        if (prevNewsEle) {
            prevNewsEle.classList.replace('is-active', 'is-leaving');
        }

        // 上に消えたニュースを下の位置に戻してから、下から表示する
        const newsEle = newsEles[index];
        newsEle.classList.remove('is-leaving');
        void newsEle.offsetWidth;
        newsEle.classList.add('is-active');

        newsDotEles.forEach((newsDotEle, dotIndex) => {
            newsDotEle.style.removeProperty('--progress');
            if (dotIndex === index) {
                newsDotEle.setAttribute('aria-current', 'true');
            } else {
                newsDotEle.removeAttribute('aria-current');
            }
        });

        currentIndex = index;
        elapsed = 0;
    }

    function updateNews(time) {
        // 非表示のタブではrequestAnimationFrameが止まるため、戻ったときに経過時間が飛ばないように1フレームの経過時間に上限を設ける
        if (lastTime !== null) {
            elapsed += Math.min(time - lastTime, 100);
        }
        lastTime = time;

        if (elapsed >= NEWS_ENTER_DURATION + NEWS_SHOWN_DURATION) {
            showNews((currentIndex + 1) % newsEles.length);
        }
        // 進捗は下から表示し終えてから、上に消え始めるまでの間で表示する
        const progress = Math.max(elapsed - NEWS_ENTER_DURATION, 0) / NEWS_SHOWN_DURATION;
        newsDotEles[currentIndex].style.setProperty('--progress', progress);
        requestAnimationFrame(updateNews);
    }

    if (newsEles.length) {
        showNews(0);
    }
    if (newsEles.length > 1) {
        requestAnimationFrame(updateNews);
    }
}

// 「全て表示」の場合は、表示したフォームの入力欄をsearch_form.jsで選択する
// ニュースの切り替えボタンを作ると入力欄が下がるため、その後に判定する
if (keywordElement && isPC && !isShownAllSearch && isInFirstScreen(keywordElement)) {
    keywordElement.focus({ preventScroll: preventFocusScroll });
    keywordElement.click();
}

if (isShownAd) {
    async function setad(view, click) {
        const csrf = await getCSRF();
        await fetch(
            baseURL() + "/api/ad/" + adId + "/?format=json",
            {
                method: "PUT",
                headers: {
                    'Content-Type': 'application/json',
                    'X-CSRFToken': csrf
                },
                body: JSON.stringify(
                    {
                        "view": view,
                        "click": click,
                    }
                ),
                credentials: 'include',
            }
        )
    };

    let onceView = false;
    window.addEventListener('scroll', async function () {
        const target_position = document.querySelector('#ad').getBoundingClientRect().top;
            if (target_position <= window.innerHeight && onceView !== true) {
                onceView = true;
                await setad(adView + 1, adClick);
            }
        }
    );

    let onceClick = false;
    function onYouTubeIframeAPIReady() {
        var player = new YT.Player('player', {
            events: {
                'onStateChange': onPlayerStateChange
            }
        });

        async function onPlayerStateChange(event) {
            if ((event.data == YT.PlayerState.PLAYING) && (onceClick !== true)) {
                await setad(adView + 1, adClick + 1);
                onceClick = true;
            }
        }
    }
}
