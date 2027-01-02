# 全て歌詞の所為です。 README

## 全て歌詞の所為です。とは  
『全て歌詞の所為です。』とは「[界隈曲](https://dic.nicovideo.jp/a/%E7%95%8C%E9%9A%88%E6%9B%B2)」と呼ばれる音楽ジャンルに焦点を当てた界隈曲情報掲載サイトです。  
以下のような機能があります。

- 界隈曲の情報の掲載機能
- 界隈曲の情報の閲覧機能
- 界隈曲の情報の検索機能
- 界隈曲の歌詞の作成機能(全て蛇の目の所為です。)
- 界隈曲の宣伝機能(すべかしDSP)
- 設定機能

## セットアップ方法

1\. 前提条件
gitコマンドとpythonコマンドが使えることが前提です。  
Pythonは本番環境に合わせて3.12を使ってください（Pillowの要件により3.10以下ではライブラリをインストールできません）。  
`python`コマンドが未定義の場合、`python3`等のコマンドを用いてください。  
  
2\. クローン

```bash
git clone https://github.com/izumin2000/subekashi.git --depth 1
```

3\. カレントディレクトリの変更

```bash
cd subekashi
```
  
4\. 仮想環境の作成（必要に応じて）

pythonのvenvを利用して仮想環境`.env`を作成します。  

```bash
python -m venv .env
```
  
5\. 仮想環境の起動（必要に応じて）  

```bat
@REM Windows PowerShell用
.env/Scripts/activate.ps1;
@REM Windows CMD用
.env\Scripts\activate.bat
```
```bash
# Linux用
source .env/bin/activate
```
  
6\. ライブラリのインストール  

```bash
pip install -r requirements.txt
```
  
7\. local_setting.pyの作成  

```bat
@REM Windows用
copy config\local_settings_sample.py config\local_settings.py
```
```bash
# Linux用
cp config/local_settings_sample.py config/local_settings.py
```
※ cpコマンドを利用できない場合は、別のファイルをコピーするコマンドかエクスプローラーを利用してください。
  
8\. シェルの起動  

```bash
python manage.py shell
```
  
9\. 鍵の生成  
以下のpythonコードを実行して鍵を生成します。  
鍵の値はコピーしてください。  

```py
from django.core.management.utils import get_random_secret_key
get_random_secret_key()
quit()
```

`quit()`実行時にエラーが出力されることがありますが、気にしなくて大丈夫です。  
  
10\. local_settings.pyの設定  
`config/local_settings.py`を開き、コピーした値を`SECRET_KEY`に代入します。

```py
SECRET_KEY = "=*************************************************"
```
  
11\. マイグレーション  

```bash
python manage.py makemigrations
python manage.py migrate
```

12\. データベースの初期値の設定  
マイグレーションした直後はデータベースにデータが入っておらずエラーになる処理がある為、以下のコマンドを実行して初期値を追加します。  

```bash
python manage.py loaddata data.json
```

初期値には全てあなたの所為です。の全曲と『12』・『15』・『17』のほか、開発用のサンプルデータが登録されています。  
サンプルデータは「サンプル」から始まる名前の作者・曲・記事などで、曲のカテゴリやフラグ、別名の種別、編集履歴、お問い合わせ、宣伝、年表、記事など、モデルごとの様々なデータを含みます。  
`stats`・`word`・`ai`・`timeline`・`delete`・`youtube`コマンドを実行した後のデータも含むため、これらのコマンドを実行しなくても、統計・歌詞作成・プレラ・削除済みのURLなどの画面を確認できます。  
月次統計は2026年11月分までです。最新の月まで反映するには`python manage.py stats`を実行してください。  
APIキー（曲のAPIの登録・変更・削除用）のサンプルは、`is_active`が`false`の無効なダミーのため使えません。使うときは管理サイトで発行してください。  
編集者のIPアドレスはダミーのため、`python manage.py ip`では復号できません。曲のURLのうち「sAmPlE」から始まる動画IDはダミーのため、サムネイルは表示されません。  
  
13\. 定数ファイルの作成（必要に応じて）  
全て歌詞の所為です。では高頻度で変わる定数ファイルを.gitignore対象で`subekashi/constants/dynamic`に保存しております。  
必要に応じて以下のコマンドを実行して定数ファイルを生成してください。  

```bash
python manage.py const
```
  
## 起動方法  

1\. 仮想環境の起動（venvを利用している場合）  
仮想環境`.env`を起動します。  

```bat
@REM Windows PowerShell用
.env/Scripts/activate.ps1;
@REM Windows CMD用
.env\Scripts\activate.bat
```
```bash
# Linux用
source .env/bin/activate
```
  
2\. サーバー起動  

```bash
python manage.py runserver
```
  
3\. アクセス  
[http://subekashi.localhost:8000/](http://subekashi.localhost:8000/) にアクセスとアプリの画面が表示されます。  
エラーが発生した場合はissueで報告してください。  
  
## Dockerで起動する

Pythonの環境を用意せずに、Dockerだけで起動できます。Docker Composeが使えることが前提です。

```bash
docker compose up --build
```

[http://subekashi.localhost:8000/](http://subekashi.localhost:8000/) にアクセスするとアプリの画面が表示されます。  
`subekashi/`と`article/`はコンテナと共有しているため、これらの編集は再ビルドなしで反映されます（Pythonのファイルは自動でリロードされます）。  
  
`config/local_settings.py`とDB（`db.sqlite3`）は、ビルド時にイメージの中で生成したものを使います。手元のものは使われません。そのため、次の場合は操作が必要です。

- `config/`を変更したとき: `docker compose up --build`で再ビルドする。コンテナが作り直されるため、コンテナ内のDBの変更は消える
- ビルドしたあとにマイグレーションが変わったとき（`git pull`やブランチの切り替えなど）: `docker compose exec subekashi python manage.py migrate`を実行する。`You have N unapplied migration(s)`と表示されたときも同じ
- モデルを変更したとき: `docker compose exec subekashi python manage.py makemigrations`でマイグレーションを作り、`migrate`を実行する。作られたファイルは手元の`subekashi/migrations/`に保存される
- マイグレーションの少ないブランチに戻ったときや、`already exists`のようなエラーでDBが食い違ったとき: `docker compose down -v`のあと、`docker compose up --build`でDBを作り直す。コンテナ内のDBの変更は消える

## 全て歌詞の所為です。APIについて
全て歌詞の所為です。上で登録された情報はRESTfulなAPIで提供しています。  
APIは全てのオリジンから利用できます（`Access-Control-Allow-Origin: *`）。Cookie等の認証情報を付けたクロスオリジンリクエストには対応していません。  
ただし、曲の登録・変更・削除（取得以外）のAPIは、管理者が発行したAPIキーが必要です。利用したい場合は開発者に問い合わせてください（詳しくは「Song API（登録・変更・削除）」を参照）。

### Song API
**エンドポイント**: [https://lyrics.imicomweb.com/api/song](https://lyrics.imicomweb.com/api/song)
**メソッド**: GET, HEAD, OPTIONS（登録・変更・削除は「Song API（登録・変更・削除）」を参照）
**レート制限**: 2リクエスト/秒

全て歌詞の所為です。に登録された曲の情報を取得できます。  
ユーザーが削除した曲は含まれません（`/api/song/{song_id}`で取得した場合も404になります）。

#### クエリパラメータ

**テキスト検索（部分一致、大文字小文字を区別しない）**
- `title`: タイトルで検索（最大500文字）
- `author`: 作者名で検索（最大500文字）
- `lyrics`: 歌詞で検索（最大10000文字）
- `url`: URLで検索（最大500文字）
  - 自動的にURLが正規化されます（YouTubeの短縮、クエリパラメータの削除など）
- `keyword`: タイトル、作者、歌詞、URLを横断検索（最大500文字）
  - 自動的にURLが正規化されます

**完全一致検索**
- `title_exact`: タイトルで完全一致検索（最大500文字）
- `author_exact`: 作者名で完全一致検索（最大500文字）

**数値範囲フィルタ（1以上の値のみ）**
- `view_gte`: 視聴回数の下限（1以上の整数）
- `view_lte`: 視聴回数の上限（1以上の整数）
- `like_gte`: いいね数の下限（1以上の整数）
- `like_lte`: いいね数の上限（1以上の整数）

**日時範囲フィルタ**
- `upload_time_gte`: アップロード日時の下限（ISO 8601形式）
- `upload_time_lte`: アップロード日時の上限（ISO 8601形式）

**真偽値フィルタ**

- `is_subeana`: すべあな曲かどうか
- `is_joke`: ネタ曲かどうか
- `is_draft`: 下書きかどうか
- `is_original`: オリジナル模倣曲かどうか
- `is_inst`: インスト曲かどうか
- `is_deleted`: 動画が非公開/削除済みかどうか
- `is_limited`: すべかし内で限定公開かどうか
- `is_special`: スペシャルデザインの曲かどうか
- `is_collab`: 合作の曲（作者が2人以上の曲）かどうか
- `is_on_timeline`: すべあな界隈年表に載っている曲かどうか
  - 指定した場合（`False` を含む）はすべあな曲のみになり、`is_subeana` の指定は無視されます
- `is_lack`: 不完全な曲（情報が欠けている曲）
  - `True` で不完全な曲のみ、`False` で不完全な曲を除外します（以前は `False` を指定しても絞り込まれませんでした）

**特殊フィルタ**

- `imitate`: 模倣元の曲のsong ID（整数）
- `imitated`: 被模倣の曲のsong ID（整数）
- `guesser`: 候補（タイトル・チャンネル・URLを検索、最大500文字）
- `mediatypes`: メディアタイプ（正規表現対応、最大100文字）

**ページネーション**
- `page`: ページ番号（デフォルト: 1、最小: 1）
- `size`: 1ページあたりの件数（デフォルト: 50、最小: 1）

**ソート**
- `sort`: ソート順を指定
  - 利用可能な値: `id`, `-id`, `title`, `-title`, `author`, `-author`, `upload_time`, `-upload_time`, `view`, `-view`, `like`, `-like`, `post_time`, `-post_time`, `imitate_count`, `-imitate_count`, `imitated_count`, `-imitated_count`, `random`
  - `-`を付けると降順、付けないと昇順
  - `id`は登録日時順（登録が古い順）、`-id`は登録が新しい順
  - `imitate_count`は模倣元の数（その曲が模倣している曲の数）、`imitated_count`は模倣曲の数（その曲を模倣している曲の数）の順。数が同じ曲は登録が新しい順
  - `random`を指定するとランダムソート

**注意事項**
- YouTube関連のフィルタ（view, like, upload_time）やソートを使用する場合、`mediatypes`を指定しない限り、自動的にYouTube動画のみに絞り込まれます
- view関連のフィルタまたはソートを使用する場合、view >= 1 の曲のみが対象となります
- like関連のフィルタまたはソートを使用する場合、like >= 1 の曲のみが対象となります
- sort=upload_time / sort=-upload_time を使用する場合、upload_time が null の曲は結果から除外されます
- view、likeの値は1以上の整数のみ受け付けます。0以下の値を指定するとバリデーションエラーが発生します
- バリデーションエラーが発生した場合、400 Bad Requestと共にエラーメッセージが返されます

#### レスポンス形式

**一覧取得時**
```json
{
  "count": 100,
  "page": 1,
  "size": 50,
  "max_page": 2,
  "result": [
    {
      "id": 1,
      "title": "タイトル",
      "authors": [
        {
          "id": 1,
          "name": "作者"
        },
        ...
      ],
      "url": [
        "https://youtu.be/VIDEO-00000",
        "https://youtu.be/VIDEO-00001"
      ],
      ...
    }
  ]
}
```

- `count`: 検索条件に一致する曲の総数
- `page`: 現在のページ番号
- `size`: 1ページあたりの件数
- `max_page`: 最大ページ数
- `result`: 曲のリスト

**個別取得時（/api/song/{song_id}）**
```json
{
  "id": 1,
  "title": "タイトル",
  "authors": [
    {
      "id": 1,
      "name": "作者"
    },
    ...
  ],
  "url": [
    "https://youtu.be/VIDEO-00000",
    "https://youtu.be/VIDEO-00001"
  ],
  ...
}
```

**`url`フィールドについて**
`url`は登録されたURLの配列です。複数のURLが登録されている場合はすべて含まれます。URLが未登録の場合は空配列`[]`が返されます。

**`imitates` / `imitateds`フィールドについて**
`imitates`はこの曲が模倣している曲のsong IDの整数配列です。`imitateds`はこの曲を模倣している曲のsong IDの整数配列（`imitates`の逆参照）です。いずれも模倣関係がない場合は空配列`[]`が返されます。

### Song API（登録・変更・削除）
**エンドポイント**: `POST /api/song/`（登録）、`PUT`・`PATCH /api/song/{song_id}/`（変更）、`DELETE /api/song/{song_id}/`（削除）  
**認証**: `X-API-Key`ヘッダーにAPIキーを指定  
**レート制限**: 2リクエスト/秒（曲の取得と共通）

> **利用したい場合は、開発者に問い合わせてください。** 曲の登録・変更・削除（取得以外）のAPIは、管理者が発行したAPIキーを持つ利用者だけが使えます。APIキーは公開しておらず、誰でも使えるものではありません。利用したい場合は、[お問い合わせ](https://lyrics.imicomweb.com/contact/)から開発者に連絡してください。

サイトの画面の「新規登録」「編集」「削除」と同じ処理を実行します。入力のチェック（作者・タイトル・URLの重複・掲載拒否の作者など）・編集履歴・Discordへの通知は画面と同じで、編集者はリクエストを送ったIPアドレスから決まります。

- Cookieのセッションでは認証しないため、管理サイトにログインしていてもAPIキーが必要です。APIキーがあればCSRFトークンは不要です
- APIキーが無い・間違っている場合は403が返ります
- ブラウザ上の他のサイトのJavaScriptからは呼び出せません（CORSで`X-API-Key`ヘッダーを許可していません）。サーバーやスクリプトから呼び出してください
- リクエストの本文はJSON（`Content-Type: application/json`）です。フォーム形式も受け付けます
- 真偽値はJSONの`true`/`false`で指定します（文字列の`"true"`/`"false"`も可）。それ以外の値は400になります

**登録（`POST /api/song/`）**

| フィールド | 型 | 内容 |
| --- | --- | --- |
| `title` | 文字列 | タイトル。`url`を指定しない場合は必須 |
| `authors` | 文字列または配列 | 作者。カンマ区切りの文字列か配列。`url`を指定しない場合は必須 |
| `url` | 文字列 | YouTubeのURL（1つだけ）。指定すると、`title`と`authors`は動画から取得し、リクエストの値は使いません。それ以外のURLは、登録後に変更で追加してください |
| `allow_dup_url` | 文字列 | 登録済みのURLと重複して登録するとき、`url`と同じURLを指定 |
| `category` | 文字列 | `song`（既定）・`arrange`・`otomad`・`medley`・`omnibus`・`notice`・`offv`・`cover`・`meme` |
| `is_original` `is_deleted` `is_joke` `is_inst` `is_questionable` | 真偽値 | 既定は`false` |
| `is_subeana` | 真偽値 | 既定は`true` |

成功すると201と、登録した曲の情報（`GET /api/song/{song_id}`と同じ形）を返します。`is_questionable`が`true`のときは、`is_original`は`false`になります。

**変更（`PUT`・`PATCH /api/song/{song_id}/`）**

登録のフィールドに、`imitate`（模倣元のsong IDの配列またはカンマ区切り）・`lyrics`（歌詞）・`is_draft`（下書き）を加えたものです。`url`は配列またはカンマ区切りで、指定した一覧に置き換わります（含まれないURLは外れます）。`PUT`と`PATCH`は同じ動きで、**指定しなかったフィールドは今の値のまま**です。成功すると200と、変更後の曲の情報を返します。

**削除（`DELETE /api/song/{song_id}/`）**

本文に`{"reason": "削除の理由"}`を指定します（必須）。曲は論理削除され、検索・API等に表示されなくなります。成功すると204（本文なし）を返します。

**エラー**

| ステータス | 内容 |
| --- | --- |
| 400 | 入力の誤り。`{"error": "..."}`（画面と同じメッセージ） |
| 403 | APIキーが無い・間違っている、BANされた編集者（`{"detail": "..."}`）。ロックされた曲の変更・削除（`{"error": "..."}`） |
| 404 | 曲が見つからない。`{"error": "..."}` |
| 410 | 削除された曲の変更・削除。`{"error": "..."}` |
| 429 | レート制限（2リクエスト/秒）を超えた |
| 500 | 処理中のエラー（Discordへの通知の失敗など）。`{"error": "..."}` |

```bash
curl -X POST https://lyrics.imicomweb.com/api/song/ \
  -H "X-API-Key: <APIキー>" \
  -H "Content-Type: application/json" \
  -d '{"title": "曲名", "authors": "作者A,作者B"}'

curl -X PATCH https://lyrics.imicomweb.com/api/song/{song_id}/ \
  -H "X-API-Key: <APIキー>" \
  -H "Content-Type: application/json" \
  -d '{"lyrics": "歌詞"}'
```

### Ad API
**エンドポイント**: [https://lyrics.imicomweb.com/api/ad](https://lyrics.imicomweb.com/api/ad)
**メソッド**: GET, HEAD, OPTIONS, PUT, PATCH

全て歌詞の所為です。に登録された宣伝の情報を取得・更新できます。

- **GET**: 宣伝情報の取得
- **PUT/PATCH**: `view`（閲覧数）と`click`（クリック数）フィールドのみ更新可能
  - これら以外のフィールドを更新しようとするとバリデーションエラーが返されます
- **POST/DELETE**: 使用不可

### AI API
**エンドポイント**: [https://lyrics.imicomweb.com/api/ai](https://lyrics.imicomweb.com/api/ai)
**メソッド**: GET, HEAD, OPTIONS, PUT, PATCH

全て蛇の目の所為です。が作成した歌詞の情報を取得・更新できます。

- **GET**: 作成歌詞の取得
- **PUT/PATCH**: `score`（評価スコア）フィールドのみ更新可能
  - このフィールド以外を更新しようとするとバリデーションエラーが返されます
- **POST/DELETE**: 使用不可

### その他のデータのAPI
**メソッド**: GET, HEAD, OPTIONS
**レート制限**: 2リクエスト/秒

作者・プレラ・編集履歴などの情報を取得できます。`/api/<名前>`で一覧を、`/api/<名前>/{id}`で1件を取得します。並び順に記載が無いものはID順です。

| エンドポイント | 内容 | 絞り込み（完全一致） |
| --- | --- | --- |
| [/api/author](https://lyrics.imicomweb.com/api/author) | 作者。`aliases`（作者に登録された別名の`name`・`alias_type`）と`links`（リンクのURLの配列）を含む | なし |
| [/api/prush](https://lyrics.imicomweb.com/api/prush) | プレラ（プレミアラッシュ） | なし |
| [/api/history](https://lyrics.imicomweb.com/api/history) | 編集履歴（新しい順） | `song`（song ID）、`author`（作者のID）、`editor`（編集者のID） |
| [/api/contact](https://lyrics.imicomweb.com/api/contact) | 回答済みのお問い合わせ（新しい順） | なし |
| [/api/word](https://lyrics.imicomweb.com/api/word) | 全て蛇の目の所為です。の単語の入れ替え候補 | `word`、`hinshi`、`katsuyou` |
| [/api/stats](https://lyrics.imicomweb.com/api/stats) | 月ごとの統計（年・月の順） | `songrange`（`all`、`subeana`、`xx`） |
| [/api/article](https://lyrics.imicomweb.com/api/article) | 記事（公開日時の新しい順）。`/api/article/{article_id}`で1件を取得 | `tag` |

**ページネーション**
- `page`: ページ番号（デフォルト: 1、最小: 1）
- `size`: 1ページあたりの件数（デフォルト: 50、最小: 1、最大: 1000。1000を超える値は1000になります）

一覧はSong APIと同じく`count`・`page`・`size`・`max_page`・`result`を返します。

**注意事項**
- 編集履歴の`editor`は編集者のIDです。編集履歴を非公開にしている編集者の場合は`null`になり、その編集者のIDで絞り込んだ結果は空になります
- 非公開の記事・公開日時の前の記事は含まれません
- 絞り込みの値が不正な場合、400 Bad Requestと共にエラーメッセージが返されます

## 曲の削除と復元（管理者向け）
ユーザーが曲の編集画面の「削除」から送信すると、曲は論理削除され（`Song.is_removed`がTrue）、DBには残ります。  
削除した曲は、検索・作者のページ・API等に表示されません。曲のページには、曲名と直近の削除理由、「削除を取り消す」ボタンが表示されます。

### 復元する
ユーザーは曲のページの「削除を取り消す」ボタンで復元できます。ただし、ロックされた曲と、曲のURLが削除していない他の曲に登録されている曲（削除している間に、その曲だけに紐づいていたURLが別の曲に登録された場合）は、ボタンが表示されず復元できません。

管理サイトで復元する場合は、次の手順で行います。

1. 管理サイトの曲の一覧（`/admin/subekashi/song/`）で、「is removed」を「はい」で絞り込む
2. 曲を開き、「Is removed」のチェックを外して保存する

作者・URL・模倣関係は、削除前のまま戻ります。  
管理サイトで復元する場合は、URLが他の曲に登録されていても復元できてしまい、そのURLが2曲に紐づくため、管理サイトのSongLinkで確かめてください。

### 完全に削除する
`python manage.py delete <song_id>`を実行します。曲のURLは「削除された曲のURL」（`SongLink.is_removed`がTrue）になり、再び登録できなくなります。URLを登録できるままにする場合は、`--keep-links`を付けます。

## 作成歌詞の掲載（管理者向け）
トップと`/ai/`には、全て蛇の目の所為です。が作成した歌詞のうち、`score`が5のものを掲載します。公開APIで付けられる評価は1〜4のため、掲載する歌詞は管理サイトで選びます。

1. 管理サイトの作成歌詞の一覧（`/admin/subekashi/ai/`）で、「genetype」を「janome」、「score」を「4」で絞り込む
2. 掲載する歌詞の`score`を5にして保存する

トップに出るのは、`score`が5の歌詞のうちidが新しい11件です。掲載をやめるときは、`score`を4以下にします。

## 死活監視（管理者向け）
GitHub Actions（`.github/workflows/healthcheck.yml`）が15分ごとに本番の`/health/`にアクセスします。`/health/`は、アプリが応答してDBに接続できれば200を返します。30秒空けて3回とも失敗すると、Discordに通知します。復旧するまで、実行のたびに通知されます。

通知先は、リポジトリの Settings → Secrets and variables → Actions に、`ERROR_DISCORD_URL`という名前でDiscordのWebhook URLを登録してください。

- 通知を試すには、Actionsの「Health Check」の「Run workflow」で、URLに存在しないページを指定して実行します
- 定期実行は、混雑時に遅れたり抜けたりすることがあります
- リポジトリの活動が60日間ないと、定期実行が自動で無効になります。「Health Check」の「Enable workflow」で再開してください

## コントリビューション
全て歌詞の所為です。ではプルリクエストを積極的に受け入れています。  
主に以下のことをやっていただけると嬉しいです。  

- スペシャルデザインの追加
- バグの修正
- issueの内容
  - 具体的な内容については、コメントしてくれたら回答します。
  - assigneeが私のissueでも、相談していただけたら、担当することができるかもです。

その他、issueの起票だけでも助かります。  
マージの場所はmainでお願いします。  
PRにはClaude Code Actionsを使用しております。  

## 開発時の注意
全て歌詞の所為です。ではXSS等の対策として、Content Security Policy（CSP）を設定しています（`subekashi/middleware/csp.py`）。  
コードや記事を追加する際は以下に注意してください。

### JavaScript
- `onclick`・`oninput`等のイベントハンドラ属性は実行されません。JSの文字列で組み立てて`innerHTML`に入れるHTMLも同様です。`addEventListener`で登録してください
  - チュートリアルの表示は`data-tutorial="キー"`、入力の変更時のフォームの送信は`<form data-auto-submit>`で行えます
- テンプレートに直接書く`<script>`には`nonce="{{ csp_nonce }}"`を付けてください。`src`で読み込むスクリプトには不要です
- `eval`・`new Function`・`setTimeout("文字列")`・`javascript:`で始まるURLは使えません

### 外部のリソース
- 外部のスクリプト・画像・フォント・iframe・通信先を追加する場合は、`subekashi/middleware/csp.py`の`CSP_DIRECTIVES`にドメインを追加してください
- CDNから読み込むCSS・JSはバージョンを固定したURLにし、`integrity`属性と`crossorigin="anonymous"`を付けてください

### CSRFトークン
- `csrftoken`クッキーはJSから読み取れません。JSからPOST・PUT等を送るページでは、テンプレートに`{% csrf_token %}`を置き、`getCSRF()`でトークンを取得してください
- `input`要素をまとめて取得する処理では、`{% csrf_token %}`が出力するhiddenの`input`も含まれるため、必要に応じて`:not([type="hidden"])`で除外してください
- GETのフォームには`{% csrf_token %}`を入れないでください（トークンがURLに含まれてしまうため）

### APIとエスケープ
- `/api/`以下のレスポンスは全てのサイトから読み取れます（Cookieは送られません）。他のサイトに読み取られて困る情報を`/api/`以下で返さないでください
- ユーザーの入力値をHTMLに埋め込む場合は、Pythonでは`django.utils.html.escape()`、JSでは`escapeHtml()`でエスケープしてください。テンプレートで`|safe`を使う値にユーザーの入力値を含めないでください

### 記事
- 記事本文の`<script>`には表示時に自動でnonceが付与されるため、そのまま実行されます。記事のHTMLに書いた`onclick`等は実行されないため、`<script>`内で`addEventListener`を使ってください
- 外部サイトの画像は表示されません。画像は`article/static/article/image/`に置いてください
- 埋め込みはYouTubeの動画・X（Twitter）のポストが利用できます。それ以外のサービスの埋め込みや外部への通信は`CSP_DIRECTIVES`への追加が必要です
- 記事の追加後は、ブラウザの開発者ツールのコンソールに「Content Security Policy」のエラーが出ていないことを確認してください

テンプレート・静的JSにイベントハンドラ属性が含まれていると、`subekashi/tests/test_security.py`のテストが失敗します。

## リンク集

- [全て歌詞の所為です。](https://lyrics.imicomweb.com/)

- [全て歌詞の所為です。 YouTube](https://www.youtube.com/@subekashi)

- [全て歌詞の所為です。 YouTube サブ](https://www.youtube.com/@lyricsokiba)

- [全て歌詞の所為です。 X](https://x.com/subekashi)

- [全て歌詞の所為です。 X サブ](https://x.com/lyricsokiba)

## スペシャルサンクス

- [亦組](https://github.com/h-u-t-e-i)

- [忌み名。](https://x.com/imina_371_)

## クレジット
本ソフトでは表示フォントに「源全角ゴ改」(<https://drive.google.com/drive/folders/19WidrJoCmI5qLJV-eR_ydURIwxB2-DS>) を使用しています。
Licensed under SIL Open Font License 1.1 <http://scripts.sil.org/OFL>
© 2021 全て語り手の所為です。

本ソフトでは表示フォントに「Noto Sans JP」(<https://fonts.google.com/selection?query=noto>) を使用しています。
Licensed under SIL Open Font License 1.1 <http://scripts.sil.org/OFL>
© 2014-2021 Adobe (<http://www.adobe.com/>), with Reserved Font Name 'Source'
