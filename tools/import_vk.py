"""Import the music rows of a locally saved VK My Tracks page without running it."""

import argparse
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import tempfile


def clean(text):
    return " ".join(text.split())


def parse_duration(text):
    if not re.fullmatch(r"(?:\d+:)?\d+:[0-5]\d", text):
        raise ValueError("unrecognized duration")
    parts = [int(x) for x in text.split(":")]
    if len(parts) == 3 and parts[1] > 59:
        raise ValueError("bad minutes in duration")
    return sum(value * 60**i for i, value in enumerate(reversed(parts))) * 1000


class MusicRows(HTMLParser):
    """Only collect the typography fields inside an audio row."""

    def __init__(self):
        super().__init__()
        self.tracks = []
        self.depth = 0
        self.field = None
        self.skip = 0
        self.sort_id = None

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "template"):
            self.skip += 1
        if self.skip:
            return
        a = dict(attrs)
        if "data-sortable-id" in a and not self.depth:
            self.sort_id = a["data-sortable-id"]
        if "data-audio-id" in a:
            if self.depth or tag != "div" or a.get("data-testentitytag") != "audio":
                raise ValueError("unexpected audio row layout")
            self.key = a["data-audio-id"]
            if not re.fullmatch(r"-?\d+_\d+", self.key or ""):
                raise ValueError("unexpected audio identifier")
            if self.sort_id is not None and self.sort_id != self.key.split("_")[1]:
                raise ValueError("audio and sort identifiers disagree")
            self.sort_id = None
            self.depth = 1
            self.disabled = None
            self.fields = []
            self.menu = False
            return
        if not self.depth:
            return
        if tag == "div":
            self.depth += 1
            if self.disabled is None and a.get("aria-disabled") in ("true", "false"):
                self.disabled = a["aria-disabled"] == "true"
        if a.get("role") == "group":
            self.menu = True
        if self.menu:
            return
        if self.field is not None:
            if tag == self.field:
                self.nesting += 1
        elif "vkuiTypography__host" in (a.get("class") or "").split():
            if tag not in ("span", "div"):
                raise ValueError("unexpected text container")
            self.field = tag
            self.nesting = 1
            self.fields.append([])

    def handle_endtag(self, tag):
        if self.skip:
            if tag in ("script", "style", "template"):
                self.skip -= 1
            return
        if not self.depth:
            return
        if tag == self.field:
            self.nesting -= 1
            if not self.nesting:
                self.field = None
        if tag == "div":
            self.depth -= 1
            if not self.depth:
                self.finish_row()

    def handle_data(self, data):
        if self.depth and self.field and not self.menu and not self.skip and data.strip():
            self.fields[-1].append(clean(data))

    def finish_row(self):
        pos = len(self.tracks)
        if (self.field or self.disabled is None or len(self.fields) not in (2, 3)
                or not self.fields[0] or not self.fields[1]):
            raise ValueError(f"unrecognized fields at position {pos}")
        title, credits = self.fields[:2]
        # A credited name may itself contain a comma. Split only separate text nodes.
        artists = [part for part in credits if part.casefold() not in (",", "&", "feat.", "ft.")]
        if not artists:
            raise ValueError(f"missing artist at position {pos}")
        duration = parse_duration("".join(self.fields[2])) if len(self.fields) == 3 else None
        if duration is None and not self.disabled:
            raise ValueError(f"missing duration on enabled row {pos}")
        self.tracks.append({
            "position": pos,
            "track_id": self.key,
            "title": title[0],
            "version": " ".join(title[1:]) or None,
            "artists": artists,
            "duration_ms": duration,
            "ui_disabled": self.disabled,
        })


def parse_page(html, alias, expected_count=None):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}", alias):
        raise ValueError("invalid account alias")
    parser = MusicRows()
    parser.feed(html)
    parser.close()
    tracks = parser.tracks
    if parser.depth or parser.sort_id is not None or not tracks:
        raise ValueError("empty or incomplete saved music page")
    if expected_count is not None and len(tracks) != expected_count:
        raise ValueError(f"expected {expected_count} rows, found {len(tracks)}")
    return {
        "schema_version": "0.1",
        "provider": "vk_music",
        "account_alias": alias,
        "scope": "saved_html",
        "list_complete": None,
        "track_count": len(tracks),
        "tracks": tracks,
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("html", type=Path)
    cli.add_argument("--account", default="vk-1")
    cli.add_argument("--expected-count", type=int)
    cli.add_argument("--dataset", type=Path, default=Path(__file__).resolve().parents[2] / "mymusic-data")
    args = cli.parse_args()
    root = args.dataset.resolve()
    if root.is_relative_to(Path(__file__).resolve().parents[1]):
        cli.error("Keep music data outside the software repository.")
    try:
        snapshot = parse_page(args.html.read_text(encoding="utf-8-sig"), args.account, args.expected_count)
    except ValueError as exc:
        cli.error(str(exc))
    dest = root / "sources" / "vk" / f"{args.account}.json"
    text = json.dumps(snapshot, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    previous = dest.read_text(encoding="utf-8") if dest.exists() else None
    if previous and args.expected_count is None and json.loads(previous)["track_count"] > snapshot["track_count"]:
        cli.error("Fewer rows than before. Check the end of the page and specify --expected-count.")
    if text != previous:
        dest.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w", dir=dest.parent, delete=False, encoding="utf-8") as out:
            out.write(text)
        os.replace(out.name, dest)
    rows = snapshot["tracks"]
    print(f"{args.account}: {len(rows)} rows, {len({r['track_id'] for r in rows})} distinct IDs, "
          f"{sum(r['ui_disabled'] for r in rows)} disabled")


if __name__ == "__main__":
    main()
