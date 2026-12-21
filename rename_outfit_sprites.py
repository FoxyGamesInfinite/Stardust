from pathlib import Path
import re


PROJECT_DIR = Path(__file__).resolve().parent
OUTFITS_DIR = PROJECT_DIR / "Images" / "characters" / "Lila" / "Animations"

DIRECTION_CODES = {
    "N": "n",
    "NE": "ne",
    "E": "e",
    "SE": "se",
    "S": "s",
    "SW": "sw",
    "W": "w",
    "NW": "nw",
}

NAME_PATTERN = re.compile(
    r"^.*?[_-](idle_breathing|walking|running)[_-]"
    r"(north-east|north-west|south-east|south-west|north|south|east|west)\.gif$",
    re.IGNORECASE,
)


ANIMATION_PREFIXES = {
    "idle_breathing": "idle",
    "walking": "char",
    "running": "run",
}

DIRECTION_NAMES = {
    "north-east": "NE",
    "north-west": "NW",
    "south-east": "SE",
    "south-west": "SW",
    "north": "N",
    "south": "S",
    "east": "E",
    "west": "W",
}


def rename_outfit_sprites(folder, dry_run=False):
    folder = Path(folder)
    if not folder.is_dir():
        raise NotADirectoryError(folder)

    renames = []
    for source in sorted(folder.iterdir()):
        if not source.is_file() or source.suffix.lower() != ".gif":
            continue
        match = NAME_PATTERN.match(source.name)
        if not match:
            print(f"Skipped (name not recognized): {source.name}")
            continue

        animation, direction_name = match.groups()
        prefix = ANIMATION_PREFIXES[animation.lower()]
        target = folder / f"{prefix}_{DIRECTION_CODES[DIRECTION_NAMES[direction_name.lower()]]}.gif"
        renames.append((source, target))

    collisions = []
    for source, target in renames:
        if source.name.lower() != target.name.lower() and target.exists():
            collisions.append((source, target))
    if collisions:
        names = ", ".join(f"{source.name} -> {target.name}" for source, target in collisions)
        raise FileExistsError(f"Target already exists: {names}")

    for source, target in renames:
        if source.name.lower() == target.name.lower():
            continue
        print(f"{'[dry run] ' if dry_run else ''}{source.name} -> {target.name}")
        if not dry_run:
            source.rename(target)

    return len(renames)


def rename_all_outfits(root=OUTFITS_DIR, dry_run=False):
    root = Path(root)
    if not root.is_dir():
        raise NotADirectoryError(root)

    gif_files = [path for path in root.iterdir() if path.is_file() and path.suffix.lower() == ".gif"]
    if gif_files:
        print(f"Sprites: {root}")
        return rename_outfit_sprites(root, dry_run=dry_run)

    total = 0
    folders = sorted(path for path in root.iterdir() if path.is_dir())
    for folder in folders:
        print(f"Outfit: {folder.name}")
        total += rename_outfit_sprites(folder, dry_run=dry_run)
    return total


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Rename outfit GIFs for the game loader.")
    parser.add_argument("folder", nargs="?", type=Path, default=None)
    parser.add_argument("--all", action="store_true", help="Rename every outfit folder")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    if args.folder is not None:
        count = rename_outfit_sprites(args.folder, args.dry_run)
    elif args.all:
        count = rename_all_outfits(OUTFITS_DIR, args.dry_run)
    else:
        count = rename_outfit_sprites(OUTFITS_DIR, args.dry_run)
    print(f"Renamed/processed {count} file(s).")
