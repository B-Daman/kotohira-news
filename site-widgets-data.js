/* ことひらいふ 共通ウィジェット・広告用の公開設定。
   index.html から window.SITE_WIDGETS_DATA を読み込み、PCのサイドバー、
   スマートフォンの本文内ウィジェット、フッターで共通利用する。

   ── 運用ルール ─────────────────────────────────────────────────────
   ・このファイルはブラウザから誰でも閲覧できる。公開してよい情報だけを記載する。
   ・担当者の個人情報、契約金額、請求・入金状況、社内メモ等は入れない。
   ・日付は YYYY-MM-DD、日時はタイムゾーン付きISO 8601を使用する。
   ・LINEオープンチャットは、正式な参加URL・QR画像・運営主体・ルールURLを
     確認して全項目を設定するまで enabled:true にしない。
   ・enabled は文字列ではなく true / false の真偽値で記載する。
   ・広告・大型イベント枠は enabled:true かつ startDate〜endDate の期間内だけ表示する。
     startDate / endDate が空文字なら、それぞれ開始日／終了日の制限なしとして扱う。
   ・広告の id、advertiserName、placements は必須。title または image＋alt も必須。
   ・広告・大型イベント枠の画像は原則として assets/ 以下のローカル画像を指定する。

   ads の各項目:
   {id, enabled, advertiserName, title, image, alt, url,
    startDate, endDate, placements, order}
   placements は "sidebar"（PCサイドバー）または
   "mobile-inline"（スマートフォン本文内）を配列で指定する。 */
window.SITE_WIDGETS_DATA = {
  updated: "2026-12-16",

  /* 気象庁の香川県短期予報をブラウザで自動取得する。
     dataUrl は気象庁サイト内部で利用される公開JSONのため、画面側では構造検証・
     タイムアウト・24時間キャッシュ・公式ページへのフォールバックを行う。 */
  weather: {
    enabled: true,
    locationLabel: "琴平町",
    forecastAreaLabel: "香川県",
    temperaturePointLabel: "高松",
    sourceName: "気象庁",
    sourceUrl: "https://www.jma.go.jp/bosai/forecast/",
    dataUrl: "https://www.jma.go.jp/bosai/forecast/data/forecast/370000.json",
    forecastUrl: "https://www.jma.go.jp/bosai/forecast/#area_type=offices&area_code=370000",
    warningUrl: "https://www.jma.go.jp/bosai/warning/#area_type=class20s&area_code=3740300",
    cacheHours: 24,
    /* 警報・注意報（2026-05-28からの「新しい防災気象情報」形式＝r8）。旧パス
       /bosai/warning/data/warning/ は5/28で更新が止まったままHTTP 200を返すため使わない。
       warningAreaCode は琴平町。最新の発表が warningMaxAgeDays より古ければ「取得できず」扱い。
       警報（レベル3）以上が出ている時だけ、ページ上部に帯を出す。 */
    warningDataUrl: "https://www.jma.go.jp/bosai/warning/data/r8/370000.json",
    warningAreaCode: "3740300",
    warningMaxAgeDays: 30
  },

  /* 💧 早明浦ダム貯水状況ウィジェットの関連リンク（手編集）。
     貯水率などの数値は dam-data.js（fetch_dam.py が香川県「かがわの水」から1日1回自動生成）が正で、ここにはカードの
     下段に並べる外部リンクだけを置く。上から順に表示し、url が空か http(s) 以外の項目は表示しない。
     ・ダムのライブカメラ: 水資源機構 吉野川上流総合管理所トップの「各ダムのライブカメラ」欄
       （早明浦ダム左岸展望台・下流ほか6台）。気になった時に今のダムの様子を画像で辿れる
     ・ダム周辺の雨量: 国交省「川の防災情報」を早明浦ダム周辺の地図で開く（中心座標・ズーム・
       表示レイヤーはURLに固定済み）。四国の水がめに雨が降っているかを見る用途。
       PC版パス(/kawabou/pc/)。スマホでの見え方が窮屈なら /kawabou/sp/ に差し替える（同じパラメータで開ける） */
  dam: {
    /* 更新が止まった時（観測から5日超）に「最新の貯水状況を見る」で案内する先。
       水資源機構「リアルタイム水源情報」の早明浦ダムのリンク先と同じ（2026-11-11確認）。 */
    currentUrl: "https://www.river.go.jp/kawabou/pcfull/tm?itmkndCd=7&ofcCd=22552&obsCd=4&isCurrent=true&fld=0",
    relatedLinks: [
      { label: "📷 ダムのライブカメラ", url: "https://www.water.go.jp/yoshino/ikeda/" },
      { label: "🌧 ダム周辺の雨量", url: "https://www.river.go.jp/kawabou/pc/tm?zm=10&clat=33.720913019358676&clon=133.46122741699222&fld=0&mapType=0&viewGrpStg=0&viewRd=1&viewRW=1&viewRiver=1&viewPoint=1&ext=0&ofcCd=22552&itmkndCd=7&obsCd=4&viewRl=1&viewRn=1" }
    ]
  },

  /* LINEオープンチャット（配列。上から順に表示）。
     空の項目は画面側で「あれば表示」扱いのため未設定でも表示は成立する。
     ・ことひらいふ: 参加URL・QR画像・運営主体を確認済みのため公開。ルールURLは整い次第 rulesUrl に追加する。
     ・無料AI体験会: 本人提供のQR画像から参加URLを読み取り確認済み（2026-08-24）のため公開。 */
  lineOpenChats: [
    {
      id: "kotohiralife",
      enabled: true,
      name: "ことひらいふ",
      description: "琴平町の“今”を語り合うLINEオープンチャットです。イベント情報や町の話題をゆるく共有しています。",
      /* 2026-11-03 導線計測: ボタンは中継ページ /go/line-kotohilife/site/ 経由（routes.json）。
         行き先は line.me/ti/g2/LcgsGouflXLtNbOlOtrBcxeeNQJ1nADVrqhj-w。QR 画像は参加URLそのものなので QR 経由は数えない */
      joinUrl: "https://kotohilife.com/go/line-kotohilife/site/",
      qrImage: "assets/line-openchat-qr.jpg",
      rulesUrl: "",
      disclaimer: "参加・退会は自由です。個人情報の書き込みはお控えください。"
    },
    {
      id: "ai-taikenkai",
      enabled: true,
      name: "無料AI体験会",
      description: "琴平町で開催している無料AI体験会のLINEオープンチャットです。開催のお知らせや参加者からの質問のやり取りに使っています。",
      joinUrl: "https://line.me/ti/g2/PU3z3_4lS4uXqyAK8ireIVEPDXngG6QzvDjM3g?utm_source=invitation&utm_medium=QR_code&utm_campaign=default",
      qrImage: "assets/line-openchat-ai-qr.jpg",
      rulesUrl: "",
      disclaimer: "参加・退会は自由です。個人情報の書き込みはお控えください。"
    }
  ],

  /* ことひらいふの SNS（2026-11-03 本人裁定「サイトに X・Threads・Instagram を置く」）。
     サイドバーの LINE カードの下と、運営者情報の「公式アカウント」に出す。label と url だけ。 */
  snsAccounts: [
    { label: "X", url: "https://x.com/kotohilife" },
    { label: "Threads", url: "https://www.threads.com/@kotohilife" },
    { label: "Instagram", url: "https://www.instagram.com/kotohilife/" }
  ],

  /* 大型イベント告知枠（サイドバー最上段）。表示は enabled:true かつ掲載期間内のみ
     （広告と同じ日本時間判定。endDate は当日を含み、翌日から自動非表示）。
     画像は imageAlt とセットで設定しないと表示されない。
     イベント情報の正はNotionイベントDB（イベントタブ）で、ここは告知枠のみ。 */
  featuredEvents: [
    {
      id: "reitaisai-2026",
      enabled: true,
      title: "令和8年 金刀比羅宮例大祭（お十日）",
      dateLabel: "2026年10月9日(金)〜11日(日)",
      place: "金刀比羅宮・御旅所ほか",
      note: "期間中は町内で交通規制があります",
      image: "assets/thumbs/3eb0b4e5ff5b815397c5fac00df30859.webp",
      imageAlt: "金刀比羅宮例大祭で御神輿が石段を下りる様子",
      url: "https://www.konpira.or.jp/QR/02/a.html",
      startDate: "",
      endDate: "2026-10-11",
      order: 1
    },
    {
      id: "taiwan-fes-2026",
      /* 2026-09-04 台風接近のため9/5開催を延期→掲載停止。2026-10-15 振替日程（10/24）で再有効化。
         画像・URLはNotionイベントDBの振替版（新チラシ・新Instagram投稿）に差し替え済み */
      enabled: true,
      title: "第4回 台湾フェス・台湾夜市 in 琴平",
      dateLabel: "2026年10月24日(土) 15:00〜20:00",
      place: "金陵の郷（琴平町）",
      note: "入場無料",
      image: "assets/thumbs/3d70b4e5ff5b80e1861df79bddb0619b.webp",
      imageAlt: "第4回 台湾フェス・台湾夜市 in 琴平（2026年10月24日・金陵の郷）の告知画像",
      url: "https://www.instagram.com/p/DdDKu6ahjmA/",
      startDate: "",
      endDate: "2026-10-24",
      order: 1
    },
    {
      id: "cls-kotohira-2026",
      /* 2026-11-29 本人指示で掲載。日時・会場・参加費はNotionイベントDBと申込ページ（Peatix）の公開内容。
         開催日の翌日（12/6）から自動で消える */
      enabled: true,
      title: "第1回 CLS琴平（コミュニティリーダーズサミット in 琴平）",
      dateLabel: "2026年12月5日(土) 13:00〜（開場12:00）",
      place: "HAKOBUNEビル 2階（琴平町）",
      note: "本編 一般3,000円／申込はPeatix",
      image: "assets/thumbs/3ef0b4e5ff5b8189aaa3fc69d9b48512.webp",
      imageAlt: "CLS琴平（コミュニティリーダーズサミット in 琴平）2026年12月5日開催の告知画像。「偶然の出会いから、一歩未来へ。」",
      url: "https://clskotohira01.peatix.com/",
      startDate: "",
      endDate: "2026-12-05",
      order: 1
    },
    {
      id: "kotocos-2026",
      /* 2026-12-16 本人指示で掲載。内容はNotionイベントDBとチラシの公開内容。開催日の翌日（12/20）から自動で消える */
      enabled: true,
      title: "KOTOコス 2026 琴平町コスプレ撮影イベント",
      dateLabel: "2026年12月19日(土) 10:00〜16:00（雨天決行）",
      place: "町内各所（受付：琴平町文化会館2階）",
      note: "参加費2,000円・事前申込が必要",
      image: "assets/thumbs/4110b4e5ff5b8149952fca53bbca889a.webp",
      imageAlt: "KOTOコス（2026年12月19日・琴平町コスプレ撮影イベント）の告知画像。「琴平町の素敵なロケーションでコスプレ撮影しよう」",
      url: "https://www.instagram.com/p/DfZPGedj3_h/",
      startDate: "",
      endDate: "2026-12-19",
      order: 1
    }
  ],

  /* ホームの見出しの帯に敷く絵（2026-11-12）。画像のパスを入れるとその区画の帯が絵に替わる。空のままならテーマ色の帯。
     絵は横3：縦2（1536×1024px）のままでよい。帯には上下の中央（横5：縦1の範囲）だけが見える。
     その範囲の左24%までに絵柄、その右は題名を重ねるための無地の空きにする。
     生成プロンプト: SecondBrain/03_Resources/agent-outputs/kotohilife/plan/2026-11-12_見出し帯イラスト_プロンプト.yaml */
  sectionBanners: {
    news: "",
    events: "",
    campaigns: ""
  },

  footerLinks: {
    privacyPolicyUrl: "privacy.html",
    operatorUrl: "operator.html",
    contactUrl: "contact.html"
  },

  /* 広告データは契約・掲載許可が確定したものだけ追加する。 */
  ads: []
};
