# PiyoLog inactivity notifications

PiyoLogの公式データフィードを定期的に取得し、設定した記録種別が一定時間更新されていない場合にntfyへ通知するGitHub Actions構成である。

## 必要なもの

- PiyoLogアプリで作成できるデータフィードURL
- iPhone版ntfyアプリ
- GitHub Actionsを実行できるGitHubリポジトリ

## セットアップ

1. PiyoLogのアプリで「設定」→「データフィード」からフィードを作成する。
2. 無料プランでは1フィード・直近24時間が対象である。通知対象が複数ある場合は、対象期間24時間のフィードを1件使う。
3. GitHubリポジトリの「Settings」→「Secrets and variables」→「Actions」で次のリポジトリSecretsを登録する。
   - `PIYOLOG_FEED_URL`: PiyoLogからコピーしたフィードURL
   - `NTFY_URL`: 通知先URL。例: `https://ntfy.sh/推測困難なランダムなトピック名`
4. iPhoneのntfyアプリで同じトピック名を購読する。
5. GitHubリポジトリのActionsタブからワークフローを手動実行し、通知を確認する。

フィードURLはパスワードと同じ扱いにする。公開リポジトリやログへ貼り付けない。

## 項目のカスタマイズ

監視項目はリポジトリ直下の `config/items.yml` で管理する。

### 基本構造

```yaml
items:
  - name: Formula
    type: Formula
    threshold: 4h
    enabled: true

  - name: おしっこ
    type: Pee
    threshold: 6h
    enabled: true
```

各項目は次のフィールドを持つ。

| フィールド | 必須 | 説明 |
|---|---|---|
| `name` | はい | ntfy通知に表示する項目名。日本語可。空欄にできない。 |
| `type` | はい | PiyoLogデータフィードの記録種別。大文字・小文字を含めて正確に指定する。 |
| `threshold` | はい | 記録がないと判定する時間である。 |
| `enabled` | いいえ | `true`なら有効、`false`なら無効である。省略時は`true`として扱う。 |

項目名と記録種別は別々である。たとえば通知名は「ミルク」、PiyoLog側の種別は`Formula`と指定する。

### 閾値の指定方法

`threshold` には次の形式を指定できる。

| 指定例 | 意味 |
|---|---|
| `30m` または `30min` | 30分 |
| `4h` | 4時間 |
| `12h` | 12時間 |
| `2d` | 2日 |

指定できるのは正の整数と単位である。`0h`、負数、小数、単位なし、未知の単位は設定エラーになる。

実行時刻が閾値ちょうどを超えると通知対象になる。たとえば最後のミルク記録が2026-12-06 10:00で閾値が`4h`の場合、2026-12-06 14:00以降に通知する。

### 項目を追加する

監視したい記録種別を`items`配列へ追加する。

```yaml
items:
  - name: ミルク
    type: Formula
    threshold: 4h
    enabled: true

  - name: お風呂
    type: Bath
    threshold: 36h
    enabled: true

  - name: 体温
    type: Temperature
    threshold: 12h
    enabled: true
```

変更をGitHubへpushすると、次回の自動実行または手動実行で設定が反映される。

### 項目を無効化または削除する

設定は残したまま監視を止める場合は`enabled: false`を指定する。

```yaml
  - name: おしっこ
    type: Pee
    threshold: 6h
    enabled: false
```

完全に監視対象から外す場合は、その項目の`- name`から次の項目までのブロックを削除する。

### デフォルト設定

標準設定は次の項目である。

| 通知名 | 記録種別 | 閾値 |
|---|---|---|
| 水交換 | `Custom5` | 4時間 |
| うんち | `Poop` | 2日 |

子どもの生活リズムに合わせて閾値を編集する。

### 設定の制約

- `type`が同じ項目を複数登録できない。
- 有効な項目が1件もない設定はエラーになる。
- 未知のフィールドは無視するが、`name`、`type`、`threshold`は必須である。
- 記録種別のスペルや大文字・小文字を間違えると、その項目は常に未記録として扱われることがある。
- GitHub Actionsでは、設定ファイルが不正な場合ジョブが失敗する。

## 記録種別

PiyoLog公式データフィードで利用できる主な記録種別は次の通りである。記号や設定名ではなく、表の英語文字列を`type`に指定する。

| 種別 | 内容 |
|---|---|
| `BreastFeeding` | 母乳 |
| `Formula` | ミルク |
| `ExpressedBreastMilk` | 搾母乳 |
| `Pumping` | 搾乳 |
| `Sleep` | 寝る |
| `WakeUp` | 起きる |
| `Pee` | おしっこ |
| `Poop` | うんち |
| `Temperature` | 体温 |
| `Height` | 身長 |
| `Weight` | 体重 |
| `HeadCircumference` | 頭囲 |
| `ChestCircumference` | 胸囲 |
| `Foot` | 足サイズ |
| `SolidFood` | 離乳食 |
| `Snack` | おやつ |
| `Meal` | ごはん |
| `Drink` | のみもの |
| `Cough` | せき |
| `Vomiting` | 吐く |
| `Rash` | 発疹 |
| `Injury` | けが |
| `Bath` | お風呂 |
| `Medicine` | くすり |
| `Hospital` | 病院 |
| `Walk` | さんぽ |
| `Vaccination` | 予防接種 |
| `Teeth` | 歯 |
| `Milestone` | できた |
| `Custom1`〜`Custom10` | カスタム1〜10 |
| `Other` | その他 |
| `Memo` | メモ |

種別一覧はPiyoLog側の仕様変更で追加される場合がある。フィードが未知の種別を返してもプログラムは無視するが、新しい種別を監視するには公式仕様で正確な英語の種別名を確認し、`type`へ指定する。

## 通知の重複抑止

GitHub Actions Cacheに最後の記録時刻と通知済み状態を保存する。同じ未記録状態の継続中は通知を繰り返さない。記録が更新されると通知状態を解除し、再び閾値を超えた時点で通知する。

キャッシュが存在しない初回の実行では、既存のフィード範囲内に記録がない場合に限り、閾値がフィード範囲以下なら通知する。閾値がフィード範囲を超える場合は、キャッシュと記録時刻が十分に蓄積されるまで通知しない。

## フィード取得失敗の通知

フィードの有効期限切れ（作成から90日経過）などで取得に失敗した場合、最大3回の試行後にntfyへ通知する。期限切れと一時的な通信障害などは区別できないため、フィード取得エラー全般が対象である。同じ失敗が続く間は通知を1回に抑え、フィード取得に成功すると抑止状態を解除する。

通知が届いたらフィードを確認する。期限切れの場合はPiyoLogでフィードを再作成し、GitHub Secretsの`PIYOLOG_FEED_URL`を更新する。取得失敗時もGitHub Actionsのチェックは失敗として記録される。

## 実行

### cron-job.orgによる定期実行

GitHub Actionsの`schedule`は使わず、cron-job.orgからGitHub APIを呼び出して定期実行する。以下のジョブをcron-job.orgに設定する。

1. Fine-grained personal access tokenを作成する。
   - Repository accessはこのリポジトリだけに限定する。
   - Repository permissionsは`Actions: Read and write`を設定する。
2. cron-job.orgで新しいジョブを作成し、日本時間の毎時57分に実行するよう設定する。
3. リクエストを次のように設定する。

| 設定 | 値 |
|---|---|
| URL | `https://api.github.com/repos/shohei-awata/PiyoLogNotification/actions/workflows/check.yml/dispatches` |
| Method | `POST` |
| `Accept` header | `application/vnd.github+json` |
| `Authorization` header | `Bearer <作成したFine-grained token>` |
| `Content-Type` header | `application/json` |
| `X-GitHub-Api-Version` header | `2022-11-28` |
| Request body | `{"ref":"master"}` |

トークンはcron-job.orgの認証情報としてのみ登録し、リポジトリや公開ログに貼り付けない。`master`はこのリポジトリのデフォルトブランチである。cron-job.orgのTest Runを実行し、Actionsに「Check PiyoLog inactivity」の実行履歴が表示されることを確認する。

Actionsページの「Run workflow」から手動実行することもできる。定期実行は外部サービス経由のため、cron-job.org側のジョブが有効であることを確認する。

### テスト通知

- テスト通知は「Test PiyoLog Custom5 notification」を選択して「Run workflow」で送信できる。
- テスト実行では本番の設定を変更せず、Custom5だけの一時設定と閾値1分でチェックする。
- Custom5の最終記録から1分以上経過している場合にテスト通知を送る。
- テスト通知ワークフローにはスケジュール実行を設定していない。

## ローカル検証

開発環境と依存関係はuvで管理する。uvのインストール方法は[公式ドキュメント](https://docs.astral.sh/uv/getting-started/installation/)を参照する。

```powershell
uv sync --locked
uv run --locked pytest -v
uv run --locked black --check .
uv run --locked isort --check-only .
uv run --locked flake8
```

実際のフィードをローカルで確認する場合は次のように実行する。

```powershell
$env:PIYOLOG_FEED_URL="フィードURL"
$env:NTFY_URL="https://ntfy.sh/推測困難なトピック名"
uv run --locked python scripts/check_piyolog.py
```
