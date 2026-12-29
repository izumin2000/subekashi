// バリデーション
function checkButton() {
    const contentSubmitEle = document.getElementById("content-submit");
    const contentInfoEle = document.getElementById("contact-info");
    const categoryEle = document.getElementById("category");
    const detailtEle = document.getElementById("detail");
    
    // 選択肢か詳細が空なら
    if ((categoryEle.value == "") || (detailtEle.value.trim() == "")) {
        contentSubmitEle.disabled = true;
        contentInfoEle.innerHTML = `<span class="error">選択肢と詳細を入力してください。</span>`
        return;
    }
    
    // validなら
    contentSubmitEle.disabled = false;
    contentInfoEle.innerHTML = `<span class="ok">送信できる状態です。</span>`
}


// 返信一覧の検索欄は対象外にする（入力のたびに送信フォームのエラー表示が出てしまうため）
document.querySelectorAll('#contact-form input, #contact-form textarea, #contact-form select').forEach(input => input.addEventListener('input', checkButton));


// 返信一覧のキーワード検索
function normalizeSearchText(text) {
    return text.normalize("NFKC").toLowerCase();
}

const searchEle = document.getElementById("contact-search");
const countEle = document.getElementById("contact-count");
const emptyEle = document.getElementById("contact-empty");
// 検索のたびに正規化しないよう、問い合わせと返信の文字列を先に正規化しておく。区切りの改行で、2つの文字列をまたいだ一致を防ぐ
const contacts = Array.from(document.querySelectorAll(".contact")).map(ele => ({
    ele: ele,
    text: normalizeSearchText(ele.querySelector(".detail").textContent + "\n" + ele.querySelector(".answer").textContent),
}));

// 空白区切りの単語がすべて含まれる返信だけを表示する
function filterContacts() {
    const words = normalizeSearchText(searchEle.value).split(/\s+/).filter(word => word !== "");
    let count = 0;
    contacts.forEach(contact => {
        const isMatch = words.every(word => contact.text.includes(word));
        contact.ele.hidden = !isMatch;
        if (isMatch) count++;
    });
    countEle.textContent = `${count}件`;
    emptyEle.hidden = count !== 0;
}

searchEle.addEventListener("input", filterContacts);