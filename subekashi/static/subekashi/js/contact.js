// subekashi/forms.pyのEMAIL_ADDRESS_PATTERNと同じ判定にする
const EMAIL_ADDRESS_PATTERN = /[A-Za-z0-9._%+-]+@[\p{L}\p{N}_-]+(\.[\p{L}\p{N}_-]+)+/u;

// 選んでいる種類によって、連絡先の必須・任意を切り替える
function updateReplyRequired() {
    const option = document.getElementById("category").selectedOptions[0];
    const isRequired = option !== undefined && option.hasAttribute("data-reply-required");
    document.getElementById("reply_to").required = isRequired;
    document.getElementById("reply-to-required").hidden = !isRequired;
}


// バリデーション。送信できない理由を返し、送信できる場合は空文字を返す
function getValidationError() {
    const categoryEle = document.getElementById("category");
    const detailtEle = document.getElementById("detail");
    const replyToEle = document.getElementById("reply_to");
    const replyTo = replyToEle.value.trim();

    if ((categoryEle.value == "") || (detailtEle.value.trim() == "")) return "選択肢と詳細を入力してください。";
    if (replyToEle.required && replyTo == "") return "連絡先を入力してください。";
    if (EMAIL_ADDRESS_PATTERN.test(replyTo.normalize("NFKC"))) return "連絡先にメールアドレスは入力できません。";
    return "";
}

function checkButton() {
    const contentSubmitEle = document.getElementById("content-submit");
    const contentInfoEle = document.getElementById("contact-info");

    updateReplyRequired();
    const error = getValidationError();
    contentSubmitEle.disabled = error !== "";
    contentInfoEle.innerHTML = error !== ""
        ? `<span class="error">${error}</span>`
        : `<span class="ok">送信できる状態です。</span>`;
}


// 返信一覧の検索欄は対象外にする（入力のたびに送信フォームのエラー表示が出てしまうため）
document.querySelectorAll('#contact-form input, #contact-form textarea, #contact-form select').forEach(input => input.addEventListener('input', checkButton));

// URLのクエリや「戻る」で種類が選ばれた状態で開いた場合にも、必須の表示を合わせる
updateReplyRequired();
window.addEventListener("pageshow", updateReplyRequired);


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