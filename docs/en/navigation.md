# The menus in Kodi

Language: [English](navigation.md) · [한국어](../ko/navigation.md) · [Italiano](../it/navigation.md)

Open the add-on and there are four doors, in this order: **News · Channels · Search · Settings**.
Nothing else sits at the top, so a first-time user is never asked to guess where a feature hides.

Everything below the doors comes from the backend at the moment you open it. No menu holds a list
that was written into the add-on, and no menu holds a list the backend made up: sections are what
each source publishes today.

## News

The newest additions across every source, newest first, with each row badged by the source it came
from. The page is paginated, and the first row is a filter:

- **New since last visit** narrows the same feed to what arrived after your last visit on this
  device. The cursor is a per-device setting, so a second box in the house keeps its own place.
- With no saved cursor the filter row is still offered, and choosing it simply shows the full feed.

## Channels

"Channels" here means the sources themselves — the list of lanes this backend feeds from. Each row
carries the source's real name, taken from the backend, and opens:

**All · Movies · TV Shows · \<any other section the source exposes today\>**

The type rows are not fixed: a source that lists a kind of section the add-on does not know about
adds a row with the source's own wording for it. A source that publishes no movies shows no Movies
row.

Inside **Movies** and **TV Shows** the menu is:

**Recently added · Categories · Popular · \<one row per provider\>**

- the first three are aggregated: they read every source at once;
- the provider rows are the same views narrowed to one source, labelled with that source's name.

**Categories** is the source's own live taxonomy, exactly as the backend read it on the last poll.
When a source adds, renames or drops a section, the list follows on the next refresh with no add-on
update: the add-on renders what it is given.

The last row of **Channels** is **Source status**: the backend's own health, one row per adapter,
with its last poll, last success and circuit state. It is the same picture `/v1/health` gives.

## Search

A query in Korean, English or Italian, sent to the backend, answered from every source at once.
Korean input is the point: the field accepts it, the backend percent-encodes it, and results come
back with the Korean title when the source has one.

## Choosing a source

When a title is picked from a **global** menu — News, Search, or one of the aggregated views — the
add-on first shows the sources that have it, one row per source, each labelled with the source's
real name. The user picks where to play it from, and only that source's route is resolved.

Inside a **provider** view the source is already chosen, so a click plays directly. The rule is the
same everywhere: the add-on never silently picks a source for you when more than one has the title.

A source that the backend reports as carrying the same title but with no episode id for it opens
that source's episode list instead of a player, which is where the choice belongs anyway.

## Settings

The last door opens the add-on's own settings: backend address, authentication method (API key, or
username and password), language, cache TTL, page size, timeout, self-update, and the switch that
re-runs the first-run wizard on the next start.

## Empty and broken states

Every dead end has a message in the language the interface is set to, and a way back:

- no results for a query, with the query echoed;
- the backend unreachable, naming the address it tried;
- the credentials refused, naming the authentication setting to fix;
- a source that reports itself down, shown with the reason the backend gave.

Nothing is left as an empty list with no explanation, and nothing claims content that the backend
does not have.
