# 受け付け応対係（reception-tool）

店や活動の「受け付け」で使う自動応対の小さなプログラムです。

- 商品カタログ（catalog.json）と応対集（faq.json）のデータから、質問に答えます
- お客様取材表の項目を順に聞き、記録します（連絡先の欄は最初からありません）
- 答えられない事と、契約・値段・お金の話は、「上げる先」（代表／軍師／総務部）へ自動で記録します
- データに無い事は推測で答えず、「確認して返します」と返します

## 使い方

```
python3 reception.py ask "表計算作成AIの値段は？"
python3 reception.py interview
python3 reception.py list
python3 reception.py escalations
```

詳しくは「使い方マニュアル.md」をご覧ください。

## テスト

```
python3 run_tests.py
```

## 配布品と商品（販売版）の区別

このGitHub／Zenodoの公開は「配布品」です。配布と記録のための公開で、サポートは付きません。
BOOTH「AIS道具店」で売っている物は「商品（販売版）」で、使い方マニュアルと購入後のサポートが付きます。

制作者表記：AIS
