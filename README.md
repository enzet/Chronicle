# Chronicle

> A minimalist command-line journaling system for tracking daily activities,
metrics, and insights.

Chronicle is a lightweight tool that helps you systematically log and analyze
your daily life using simple, human-readable text files. It emphasizes privacy
by storing all data locally while maintaining flexibility in how you record and
review your information.

## Features

  - Chronicle uses a **simple text format**: you can use any text editor with
    our `.chr` file format.
  - It is **privacy-first**: all data stored locally on your machine.
  - You can **track multiple metrics**:
      - daily activities and events,
      - health and fitness metrics,
      - tasks and goals,
      - sleep patterns,
      - custom metrics.
  - Chronicle allows you to **generate insights**: analyze patterns and create
    summaries.
  - `.chr` files have a **flexible syntax**: intuitive format for quick entries.

## Data Format

Chronicle uses plain text files with the `.chr` extension. The syntax is
designed to be both human-readable and machine-parseable.

Each line in the file is a separate record, that can be an event (or a task),
an object definition, a special command, or a comment.

### Events and Tasks

Events are activities that have occurred, while tasks are planned future events.

<pre><code><i style="color: green;">-- Comments start with `--`.</i>

<i style="color: green;">-- Completed events.</i>
<b>listen</b> @<u>inner_french</u> e147 00:00/45:00
19:00/19:30 <b>run</b> 5.2km

<i style="color: green;">-- Tasks (prefixed with [ ] or [x]).</i>
[x] <b>do</b> <i>the dishes</i>
[ ] <b>clean</b> @<u>bathroom</u>

<i style="color: green;">-- Future events (prefixed with >>>).</i>
>>> 20:00/ <b>concert</b> @<u>radiohead</u></code></pre>

### Multiline Records

A long record may be split into several lines: a line ending with `\`
continues on the next one.

<pre><code><b>eat</b> <i>banana</i> 135kcal \
    carbs: 34 \
    protein: 2</code></pre>

A `\` inside quotes or a comment does not continue the line. A line ending with
`\` should be followed by a non-empty line.

### Values

Values in records are recognized by their form, so their order usually does
not matter:

| Value | Examples | Meaning |
|---|---|---|
| Language | `.fr`, `.en` | ISO 639-1 language code |
| Subject | `~fiction`, `~fiction/mystery`, `~language/de` | category, from general to specific |
| Tags | `!work`, `!major,fun` | arbitrary comma-separated labels |
| Season, episode | `s2`, `e15` | TV show season and episode numbers |
| Interval | `09:00/09:30`, `00:00/45:00` | time of day, or a part of a recording |
| Duration | `45:00`, `1:52:00` | minutes and seconds, or hours too |
| Volume | `120/140p`, `30%` | pages or a part of a text |
| Distance, cost | `5.2km`, `15usd` | number with a unit or a currency code |

An unknown language code is an error. A subject starting with `language`
names a language, so `learn ~language/fr 30:00` is counted as learning French.
Objects and many events, e.g. `do`, `program`, `draw`, and `clean`, accept
tags; the summary counts the time of events tagged `!major` separately.

Some values start with a word or a key, which tells what the value is:

<pre><code><b>watch</b> @<u>twin_peaks</u> s2 e5 .en subs: ru using @<u>netflix</u> place: @<u>home</u>
<b>speak</b> .fr with @<u>alice</u></code></pre>

Here `.en` is the audio language and `subs: ru` the subtitle language;
`using` introduces a service, `with` a person, and `place:` a place. When
records are rewritten, e.g. by `fmt` or `collect`, a prefix stays with its
value.

Any event accepts a place after `at`, e.g. `sleep at @home` or `program
@chronicle at office` (`watch` uses `place:`, because `at` is often a part of
video titles).

### Recurrence

Any task or planned event may repeat: `every: <period>`.

| Period | Meaning |
|---|---|
| `1d`, `3d`, `2w`, `1m`, `1y` | every N days, weeks, months, or years |
| `workday` | every day from Monday to Friday |
| `Mo`, `Mo,We,Fr` | on these weekdays |
| `1st`, `13th` | on this day of every month (the last day if the month is shorter) |

<pre><code>[ ] <b>clean</b> <i>face</i> every: 1d
[ ] <b>pay</b> for <i>rent</i> every: 1st</code></pre>

The next occurrence is counted from the date of the task, not from the date it
was done.

### Keys

Events and objects have built-in keys, like `carbs:` of `eat`. Other keys
should be declared before they are used:

<pre><code>key mood = integer for sleep, walk
key size = text for clothes, shoes
key mentor = @person for learn
key note = text for any

<b>walk</b> 5km mood: 4 note: "nice weather"</code></pre>

Types are `text`, `number`, `integer`, `date`, `duration`, and object
references like `@person`. A key declared for a type also works for its
subtypes, e.g. `clothes` for `coat`. An undeclared key is an error, with a
suggestion if it looks like a typo of a known key. If a declared key becomes
built-in in a later version of Chronicle, the declaration is still used, and a
warning is shown.

### Objects

Define reusable objects to simplify your entries:

<pre><code><b>podcast</b> @<u>innerfrench</u> = <i>Inner French Podcast</i> .fr
<b>book</b> @<u>dune</u> = <i>Dune</i> by <i>Frank Herbert</i></code></pre>

Events accept objects of a kind, including more specific kinds:

| Event    | Accepts                                 |
|----------|-----------------------------------------|
| `read`   | text: `book`, `paper`, or a plain title |
| `listen` | audio: `podcast`, `audiobook`, or a plain title |
| `cook`   | food: `dish` or `drink`                 |

A reference to an object of another kind, e.g. `read @innerfrench`, is an
error.

### People

A `person` object may have a name, a birthday, an e-mail, a phone number, and
identifiers in social networks:

<pre><code><b>person</b> @<u>alice</u> = <i>Alice</i> 12-13 alice@example.com +12025550123 telegram: alice
<b>person</b> @<u>bob</u> = <i>"Bob Smith"</i> 1990-05-07 mastodon: bob@mastodon.social github: bob</code></pre>

  - A birthday is `yyyy-mm-dd` or, if the year is unknown, `mm-dd`.
  - An e-mail and a phone number are recognized by their form. A phone number
    is in international format: `+` followed by digits.
  - Social network identifiers are written as `<network>: <identifier>`,
    without `@`, except Mastodon handles, which include the instance. Supported
    networks are `telegram`, `whatsapp`, `instagram`, `facebook`, `mastodon`,
    `x`, `bluesky`, `threads`, `linkedin`, `github`, and `youtube`. Each network
    may be given only once.

A person is referenced with `with`, e.g. `speak .fr with @alice`.

### Aliases

An alias is a short name for a part of a record. `alias <name> = <expansion>`
declares it, and `:<name>` anywhere in a later record is replaced by the
expansion:

<pre><code>alias fr = <b>learn</b> ~language/fr

:fr 30:00 <i style="color: green;">-- Same as `learn ~language/fr 30:00`.</i></code></pre>

Aliases declared in one input file can be used in all files loaded after it.
If an alias is declared again with a different expansion, the new one is
used, and a warning points to both declarations.

### Special Commands

Date entries help organize your journal chronologically:

<pre><code><b>2024-01-01</b> <i style="color: green;">-- Sets the current date.</i>
</code></pre>

### Collecting Records

Records may be written anywhere: in a phone note or any synced text file.
`collect` moves them into the year files (`<year>.chr` from input files) and
removes them from the note, keeping the rest of its text:

```shell
chronicle -i objects.chr 2026.chr collect notes.txt
```

Only dated records are moved: they should follow a date line like `2026-11-23`
(or use `--date today`). Records are added to their date after the last record
that is not a planned task, aligned to the columns of the file. Records that
look like events but cannot be parsed, e.g. with unknown objects, stay in the
note with their date. Object declarations, dated or not, are moved to
`objects.chr` (or `--objects FILE`): to the end of the `-- New objects`
section, or to the end of the file. All changed files are copied to
`~/.chronicle/backup` first; use `--dry-run` to see what would be moved.

## Example

### Chronicle file

<pre><code><b>book</b> @<u>dune</u> = <i>Dune</i> by <i>Frank Herbert</i> .en ~fiction 896p
<b>podcast</b> @<u>inner_french</u> = <i>Inner French Podcast</i> .fr

<b>2000-01-01</b>

00:00/08:00 <b>sleep</b>
09:00/09:30 <b>run</b> 5.2km

<b>read</b> @<u>dune</u> 120/140p
<b>listen</b> @<u>inner_french</u> e50 45:00

>>> 20:00/ <b>concert</b> <i>Radiohead</i>

[x] <b>buy</b> <i>milk</i>
[ ] <b>pay</b> for <i>internet</i> 15usd
</code></pre>

### Text representation

Objects:
  - Book _Dune_ by Frank Herbert, 896 pages, in English, fiction.
  - Podcast _Inner French Podcast_ in French.

1 January 2000.
  - Events:
    - 00:00—08:00 Sleep.
    - 09:00—09:30 Run 5.2 km.
    - Read _Dune_ from page 120 to 140.
    - Listen to _Inner French Podcast_ episode 50 for 45 minutes.
  - Planned:
    - 20:00 Concert _Radiohead_.
  - Tasks:
    - [x] Buy milk.
    - [ ] Pay for internet $15.

## Commands

### `view` — Visualize data

```shell
chronicle --input <files> view [--style <style>] [--colors light|dark|no] <subcommand>
```

#### `view language` — Language learning statistics

```shell
chronicle --input <files> view language \
    [--form table|plot] \
    [--file <output file>] \
    [--period day|week|month|year] \
    [--smooth <days>] \
    [--interval <days>] \
    [--plot-type fill|stack|bar|percent] \
    [--margin <hours>] \
    [--exclude-languages <lang> ...] \
    [--services <service> ...] \
    [--cumulative]
```

#### `view travel` — Travel map

```shell
chronicle --input <files> view travel [--svg-output <file>]
```

#### `view books` — Book list

```shell
chronicle --input <files> view books [--year <year>] [--title <title>] [--finished]
```

#### `view podcasts` — Podcast list

```shell
chronicle --input <files> view podcasts [--title <title>]
```

#### `view sport` — Sport activity plot

```shell
chronicle --input <files> view sport
```

#### `view objects` — Object list as HTML

```shell
chronicle --input <files> view objects
```

### `fmt` — Format files

```shell
chronicle fmt [-l <length>] [--check] [<files>]
```

Wraps records longer than `<length>` (80 by default) into several lines ending
with `\` and joins wrapped records that fit into one line back. Files are
changed in place; without files, `--input` files are formatted. Only spaces
and line breaks between tokens are changed: the beginning of the first line
(task markers and time) is kept, a prefix stays with its value, and a comment
stays at the end. `-l 0` joins all wrapped records. With `--check`, files are
not changed, and the exit code is 1 if some file would be reformatted.

### Other commands

| Command | Description |
|---|---|
| `timeline` | Print the full timeline. |
| `summary` | Print a summary of all events. |
| `shows` | Show TV show progress. |
| `movies` | List watched movies. |
| `expired` | Show expired tasks. |
| `dishes` | Show dishes log. |
| `objects` | List all objects. |
| `graph` | Build an object graph. |
| `interpret` | Interactive mode: read commands from stdin. |

## Requirements

- Python 3.12+.

## Installation

```shell
pip install .
```

## Usage

For the most detailed help, run:

```shell
chronicle --help
```

Common usage:

```shell
chronicle \
    --input <input Chronicle files> \
    <import options> \
    <command>
```

Example:

```shell
chronicle \
    --input timeline.chr \
    --import-wikimedia User1@en.wikipedia.org User2@wikidata.org \
    --import-memrise memrise.html \
    view language --form table
```

### Importing Data

- `--import-memrise`: exported Memrise `.html` files. File can be requested at
  [Memrise settings](https://app.memrise.com/settings/) by "Download Personal
  Data" button.
- `--import-duome`: exported Duome `.txt` files.
- `--import-wikimedia`: import contributions from Wikimedia projects.
  Argument format is `<username>@<url>`, e.g. `User1@en.wikipedia.org`
  or `User2@wikidata.org`.

## Vim Syntax Highlighting

Chronicle can generate a Vim syntax file for `.chr` files that highlights event
types, object definitions, timestamps, tags, languages, and other values.

### How it works

Every time `chronicle` runs it writes a generated syntax file to
`syntax/chronicle.vim` in the repository and, if `~/.vim/syntax/` exists, also
to `~/.vim/syntax/chronicle.vim`. The generated file is built from the static
header `syntax/chronicle_header.vim` with auto-generated rules for every known
event and object type appended.

### Setup

1. Associate the `.chr` extension with the `chronicle` filetype. Add this line
   to your `~/.vimrc` or `~/.config/nvim/init.vim`:

   ```vim
   au BufRead,BufNewFile *.chr set filetype=chronicle
   ```

2. Copy the pre-generated syntax file into your Vim syntax directory:

   ```shell
   cp syntax/chronicle.vim ~/.vim/syntax/chronicle.vim
   ```

   After that, re-running `chronicle` will keep `~/.vim/syntax/chronicle.vim`
   up to date automatically.

### What is highlighted

| Element | Examples |
|---|---|
| Event and object types | `sleep`, `run`, `book`, `podcast` |
| Timestamps and dates | `2024-01-01`, `09:00/09:30` |
| Object references | `@inner_french` |
| Languages | `.fr`, `.en` |
| Tags | `!work`, `!morning` |
| Recurrence | `every: 1d`, `every: Mo,Fr` |
| Subjects | `~fiction`, `~language/de` |
| Intervals and durations | `10:00/45:00`, `1:52:00` |
| Season and episode numbers | `s2`, `e15` |
| URLs | `https://...` |
| Quoted strings | `"Back to the Future"` |
| Prefixes and their values | `using @netflix`, `color: 3F856F` |
| Aliases | `alias gym = ...` |
| Comments | `-- ...` |
| Task markers | `[ ]`, `[x]` |

## VS Code Syntax Highlighting

The `syntax/vscode` directory contains a VS Code extension that adds the
`chronicle` language for `.chr` files. Its TextMate grammar
`syntax/vscode/syntaxes/chronicle.tmLanguage.json` is generated from the same
event and object classes as the Vim syntax file, and is rewritten every time
`chronicle` runs.

### Setup

1. Run `chronicle` once to generate the grammar.

2. Link the extension into the VS Code extensions directory:

   ```shell
   ln -s "$(pwd)/syntax/vscode" ~/.vscode/extensions/enzet.chronicle-0.1.0
   ```

3. Restart VS Code. Because the extension is a link, run
   “Developer: Reload Window” after `chronicle` regenerates the grammar to pick
   up new event and object types.

Besides the elements listed for Vim, the grammar highlights quoted strings,
object declarations (`book @dune = ...`), prefix words with their values
(`using @netflix`), planned events (`>>>`), and aliases (`alias`, `:name`).
`Cmd+/` toggles `--` comments.

## Neovim Integration

Chronicle provides a Lua script (`scripts/chronicle.lua`) for Neovim to help
manage tasks directly within your `.chr` files. This script adds convenient
commands and key mappings for working with tasks in your journal.

### Available Neovim Task Commands

- `:ChronicleStart` or <kbd>Space</kbd> <kbd>s</kbd>
  - Changes the event start time to the current time.

- `:ChronicleDone` or <kbd>Space</kbd> <kbd>d</kbd>
  - Marks the current task as done (completes the task under the cursor).
  - Changes the event end time to the current time.
  - If the task is recurring (e.g., contains `every: 1d`), it will
    automatically schedule the next occurrence on the appropriate date.

- `:ChroniclePause` or <kbd>Space</kbd> <kbd>p</kbd>
  - Marks the current task as done and creates a new identical task.

- `:ChronicleTomorrow` or <kbd>Space</kbd> <kbd>t</kbd>
  - Moves the planned task (`[ ]` or `>>>`) under the cursor to the next day
    without marking it as done.

- `:ChronicleNextPlanned` or <kbd>Space</kbd> <kbd>n</kbd>
  - Moves the cursor to the first planned event (`[ ]` or `>>>`) in the file.

These commands are available after sourcing the script in Neovim:

```vim
:source <path to Chronicle>/scripts/chronicle.lua
```

### Example Usage

1. Place your cursor on a task line in a `.chr` file.
2. Press <kbd>Space</kbd> <kbd>d</kbd> to mark it as done, or
   <kbd>Space</kbd> <kbd>s</kbd> to start the task.
3. If the task is recurring, the script will automatically insert the next
   occurrence on the correct date.
