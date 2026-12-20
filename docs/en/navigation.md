# The menus in Kodi

Language: [English](navigation.md) · [한국어](../ko/navigation.md) · [Italiano](../it/navigation.md)

Open the add-on and the content comes first, then the doors, in this order: **News · Films · TV
Shows · Channels · Search · Settings**. Nothing else sits at the top, so a first-time user is never
asked to guess where a feature hides. Each door carries its own icon and a line saying what stands
behind it, and the same is true one level down: the menu is drawn with the add-on's own pictures, so
a list is readable at a glance before a single label is.

A row that needs context keeps it quiet instead of gluing a prefix to the title: the source a title
came from, how many sections a source has, the day an episode aired. The default skin draws a single
line per row, so that context follows the title on the same line in a dimmer colour; a skin with a
second line draws it there too. Titles stay the source's, and an aggregated screen stays readable.

Everything below the doors comes from the backend at the moment you open it. No menu holds a list
that was written into the add-on, and no menu holds a list the backend made up: sections are what
each source publishes today.

## News

The newest additions across every source, newest first, with each row badged by the source it came
from. The page is paginated, and the first row is a filter:

- **New since last visit** narrows the same feed to what arrived after your last visit on this
  device. The cursor is a per-device setting, so a second box in the house keeps its own place.
- With no saved cursor the filter row is still offered, and choosing it simply shows the full feed.
- While the filter is on, the same first row reads **Show the whole feed** and returns to the
  complete list: a filtered feed is never a screen without a way back.

## Films and TV Shows

Two doors onto the same catalogue, split by what the thing is: **Films** opens the films every source
published, **TV Shows** opens series and their episodes, both newest first. A door is shown only
while an enabled source actually lists that kind, read from the sources' live sections: the first
screen never grows a door that opens an empty room.

Inside either one the views are the same as in Channels — Recently added · Categories · Popular —
and so is the provider row that switches to one source's own views for the same kind. A list longer
than the page size ends with a **Next page** row: a large source is browsed a screen at a time, and
the order is stable, so a page never repeats what the previous one already showed.

## Channels

"Channels" here means the sources themselves — the list of lanes this backend feeds from. The menu
is:

**All sources · \<one row per source\> · Source status**

Each source row carries the source's real name, taken from the backend, and opens that source's own
menu:

**All · Movies · TV Shows · \<any other section the source exposes today\>**

The type rows are not fixed: a source that lists a kind of section the add-on does not know about
adds a row with the source's own wording for it. A source that publishes no movies shows no Movies
row.

Inside a type there are three views:

**Recently added · Categories · Popular**

- opened from one source's row, they are that source's own views and no other channel is listed:
  inside `dotoritv` the menu stays inside `dotoritv`;
- opened from **All sources**, the same three views read every enabled source at once, and the menu
  ends with one row per provider; choosing a provider row opens that provider's own views for the
  same type.

**Categories** is the source's own live taxonomy, exactly as the backend read it on the last poll.
Inside one source the screen lists that source's sections directly. From **All sources** it is one
row per source — with the number of sections behind it — and choosing a row opens that source's own
list: the aggregate screen groups, it does not pour every source's sections into one flat list.
When a source adds, renames or drops a section, the list follows on the next refresh with no add-on
update: the add-on renders what it is given.

The last row of **Channels** is **Source status**: the backend's own health, one row per adapter,
with its last poll, last success, last error and circuit state. It is the same picture `/v1/health`
gives. Its rows are read, not clicked: a status line never opens another screen or a stream.

## Search

A query in Korean, English or Italian, sent to the backend, answered from every source at once.
Korean input is the point: the field accepts it, the backend percent-encodes it, and results come
back with the Korean title when the source has one.

The result screen starts with **Search again**, which opens the search field again: a query never
leaves you without a way to type another one.

## Choosing a source

When a title is picked from a **global** menu — News, Search, or one of the aggregated views — the
add-on first shows the sources that have it, one row per source, each labelled with the source's
real name. The user picks where to play it from, and only that source's route is resolved. A title
several sources carry appears once in such a list — the row opens this choice, it is not repeated
once per source.

Inside a **provider** view the source is already chosen, so a click plays directly. The rule is the
same everywhere: the add-on never silently picks a source for you when more than one has the title.

A source that the backend reports as carrying the same title but with no episode id for it opens
that source's episode list instead of a player, which is where the choice belongs anyway.

## Settings

The last door opens the add-on's own settings: backend address, authentication method (**API key —
LAN and internet**, or **username and password — LAN only**), language, cache TTL, page size,
timeout, source filter, device id, verbose logging and self-update, plus **Reset wizard**, which runs
the first-run setup again on the next start (language, backend address, optional credentials,
connection check) pre-filled with the stored values.

## Empty and broken states

Every dead end has a message in the language the interface is set to, and a way back:

- no results for a query, with a **Try again** row that opens the search field again;
- an empty category, series or episode list, with the same retry row for that screen;
- the backend unreachable, naming the setting to check;
- the credentials refused, naming the authentication setting to fix;
- a source that reports itself down, shown with the reason the backend gave.

Nothing is left as an empty list with no explanation, and nothing claims content that the backend
does not have.
