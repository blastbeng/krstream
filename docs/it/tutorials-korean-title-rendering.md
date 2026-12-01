# Tutorial: i titoli coreani sullo schermo

Language: [English](../en/tutorials-korean-title-rendering.md) · [한국어](../ko/tutorials-korean-title-rendering.md) · [Italiano](tutorials-korean-title-rendering.md)

Hai installato l'add-on, le liste sono piene di titoli coreani, e loro escono come caselle vuote. Non è
rotto nulla: il font con cui il tuo skin disegna semplicemente non ha l'hangul. Questa pagina è la
soluzione da dieci minuti; le note di riferimento sono in
[Risoluzione dei problemi](../it/troubleshooting.md), alla voce sui titoli coreani.

## Perché succede

Kodi 21 disegna un'etichetta con un solo font — non c'è fallback a livello di carattere — quindi quel
font deve coprire ogni carattere dell'etichetta. Il font di default di Estuary copre latino, greco e
cirillico, e non ha l'hangul. Un titolo coreano non ha lettere latine a cui appoggiarsi, quindi
scompare. Il pack linguistico coreano non serve qui: aggiunge traduzioni, non font, e l'add-on non può
cambiare i font dello skin.

## La soluzione, a mano

1. **Impostazioni → Interfaccia → Skin → Caratteri.**
2. Scegli il set che lo skin chiama **Basato su Arial**. Non è davvero Arial: punta al font
   full-Unicode di Kodi, che disegna l'hangul *e* la punteggiatura che il font di default aveva.
3. Riavvia Kodi. L'impostazione si applica sul momento, ma la copia che resta nel file delle
   impostazioni atterra solo con un'uscita pulita, quindi il riavvio è ciò che la rende stabile.

In inglese il percorso è **Settings → Interface → Skin → Fonts**, e la voce è *Arial based*. In coreano è
**설정 → 인터페이스 → 스킨 → 글꼴**, e la voce è *Arial 기반*.

## La soluzione, con lo script

`scripts/kodi-skin-font.sh` fa la stessa selezione attraverso l'interfaccia JSON-RPC di Kodi, così non ti
serve un telecomando. Eseguilo **sul box Kodi stesso** — su LibreELEC solo `/storage` è scrivibile — e
chiudi con un riavvio perché la modifica attecchisca:

```sh
curl -fsSLO https://raw.githubusercontent.com/blastbeng/krstream/main/scripts/kodi-skin-font.sh
sh kodi-skin-font.sh --restart
```

Le credenziali JSON-RPC sono lette sul box all'esecuzione; non sono mai stampate e mai committate.
Rieseguirlo è sicuro. Se un vecchio setup ha lasciato una copia utente dello skin in
`<kodi-home>/addons/skin.estuary`, `--remove-legacy-skin-copy` la cancella e il box torna allo skin
integrato più questa impostazione. Il set di font si può anche fissare con `--fontset <id>` o con la
variabile `KRSTREAM_SKIN_FONTSET`; il default è il set full-Unicode descritto sopra.

## Cosa non fare

- **Un font solo-hangul** aggiusta il coreano e rompe la punteggiatura dalla parte opposta: il piè di
  lista dell'ordinamento separa i campi con `∙` (U+2219), che i build hangul come Noto Sans KR non hanno,
  quindi una casella vuota si sposta semplicemente accanto a "Ordina per".
- **Un `.otf` OpenType** viene aperto da Kodi 21 senza errori e poi non disegna testo. Usa **TrueType
  (`.ttf`)**.
- **Un font variabile** viene renderizzato alla sua istanza di default, che per Noto Sans KR è Thin —
  l'interfaccia viene tutta sottilissima. Usa un build statico Regular (400).

## Poi guarda di nuovo

Apri il menu Categorie dell'add-on: titoli come 우리들의 발라드2 si devono leggere in coreano, menu
compresi se la lingua dell'interfaccia è l'italiano o il coreano. Lo screenshot nella
[panoramica](../it/index.md) è l'add-on con questa soluzione applicata.

Gli utenti sono responsabili dei diritti sui contenuti a cui accedono.
