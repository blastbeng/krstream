# Licenza e attribuzione

Language: [English](../en/license.md) · [한국어](../ko/license.md) · [Italiano](license.md)

## Il nostro codice

MIT. Il testo completo è in [`LICENSE`](https://github.com/blastbeng/krstream/blob/main/LICENSE).

In breve: usalo, modificalo, ridistribuiscilo, conserva l'avviso di copyright. Nessuna garanzia.

## Cosa non copre

- **Sorgenti di terze parti.** krstream non include media né catalogo di terze parti. Titoli, metadati e URL
  delle locandine vengono letti a runtime dalla tua istanza. Gli utenti sono responsabili dei diritti sui
  contenuti a cui accedono.
- **Add-on comunitari di riferimento.** La corsia Viki è stata progettata dopo l'add-on comunitario
  pubblico `plugin.video.vikir` di Arias800, i cui metadati dichiarano GPL-2 e le cui intestazioni AGPL. Non
  è stato copiato codice: schema di firma e forma degli endpoint sono comportamento documentato di un'API
  pubblica e qui sono reimplementati. Se un giorno si prendesse codice da lì, quel codice mantiene la
  licenza originale e l'attribuzione va nell'intestazione del file, non in una nota a piè di pagina.
- **Marchi e loghi.** Nessun logo o asset di marchio di terzi viene committato o hot-linkato. I nomi delle
  sorgenti compaiono solo come identificatori neutri in configurazione e documentazione.
- **Kodi.** Kodi e `inputstream.adaptive` sono progetti separati con licenze proprie; l'add-on usa solo le
  loro API pubbliche Python e del player.

## Dipendenze

Le dipendenze di backend e add-on sono pacchetti open source ordinari, fissati da lock file o intervallo di
versione, ciascuno con la propria licenza. L'add-on dipende di proposito solo dalla libreria standard di
Python, così la superficie di licenza resta piccola e si installa senza compilatore e senza scaricare
nessun modulo su un box TV.
