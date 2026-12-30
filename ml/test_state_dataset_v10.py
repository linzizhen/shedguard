"""v10 增量建集的隔离与可追溯性测试。"""

import csv
import hashlib
import json
from pathlib import Path

import numpy as np
import pytest
from build_state_dataset_v8 import dataset_hash
from build_state_dataset_v10 import build
from PIL import Image


def write_csv(path: Path, rows: list[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def fixture(root: Path) -> tuple[Path, Path, Path, list[dict[str, str]]]:
    base = root / "v9"
    base.mkdir()
    (base / "labels.json").write_text(
        '{"labels":["normal","shedding"],"input_size":224}'
    )
    manifest, review = [], []
    rng = np.random.default_rng(77)
    for i, name in enumerate(
        [
            "old.jpg",
            "web_055_BV123_f01.jpg",
            "abcd_jpg.rf.01.jpg",
            "BV123_f02.jpg",
            "abcd_jpg.rf.ff.jpg",
            "dup.jpg",
            "kept.jpg",
            "excluded.jpg",
            "unknown.jpg",
            "data/opaque_review/candidates/1.jpg",
            "suspect.jpg",
            "ignored.jpg",
            "unused.jpg",
        ]
    ):
        src = root / name
        src.parent.mkdir(parents=True, exist_ok=True)
        if name == "dup.jpg":
            src.write_bytes((root / "old.jpg").read_bytes())
        else:
            Image.fromarray(rng.integers(0, 256, (80, 80, 3), dtype=np.uint8)).save(src)
        label = {
            0: "shedding",
            7: "drop_auto",
            8: "unsure",
            11: "drop",
            12: "opaque",
        }.get(i, "normal")
        review.append({"file": name, "decision": label})
        if i < 3:
            split = ["train", "valid", "test"][i]
            rel = f"{split}/normal/{i}.jpg"
            (base / rel).parent.mkdir(parents=True)
            (base / rel).write_bytes(src.read_bytes())
            manifest.append(
                {
                    "file": rel,
                    "split": split,
                    "label": "normal",
                    "origin_name": name,
                    "source_rel": name,
                    "sha256_source": hashlib.sha256(src.read_bytes()).hexdigest(),
                    "group_id": str(i),
                    "group_size": "1",
                    "origin": "v9",
                    "label_source": "human",
                    "note": "",
                    "width": "80",
                    "height": "80",
                    "dhash": "0",
                    "species_screen": "",
                }
            )
    write_csv(base / "manifest.csv", manifest)
    (base / "stats.json").write_text(json.dumps({"dataset_hash": dataset_hash(base)}))
    return base, root / "review.csv", root / "v10", review


def test_increment_is_train_only(tmp_path: Path) -> None:
    base, source, out, rows = fixture(tmp_path)
    write_csv(source, rows)
    before = source.read_bytes()
    build(tmp_path, base, source, out, {"suspect.jpg"})
    with (out / "manifest.csv").open(encoding="utf-8") as f:
        actual = {r["source_rel"]: r for r in csv.DictReader(f)}
    assert set(actual) == {
        "old.jpg",
        "web_055_BV123_f01.jpg",
        "abcd_jpg.rf.01.jpg",
        "kept.jpg",
    }
    assert actual["old.jpg"]["label"] == "shedding"
    assert actual["kept.jpg"]["split"] == "train"
    assert source.read_bytes() == before
    assert (out / "remaining-review.csv").read_bytes() == before
    for r in actual.values():
        if r["split"] != "train":
            assert (out / r["file"]).read_bytes() == (base / r["file"]).read_bytes()
    assert json.loads((out / "verification.json").read_text())["ok"]
    with pytest.raises(FileExistsError):
        build(tmp_path, base, source, out, {"suspect.jpg"})


@pytest.mark.parametrize("case", ["holdout", "duplicate", "missing", "escape"])
def test_invalid_review_stops_before_write(tmp_path: Path, case: str) -> None:
    base, source, out, rows = fixture(tmp_path)
    if case == "holdout":
        rows[1]["decision"] = "shedding"
    elif case == "duplicate":
        rows.append(rows[0])
    elif case == "missing":
        rows.pop(0)
    else:
        rows.append({"file": "../outside.jpg", "decision": "normal"})
    write_csv(source, rows)
    with pytest.raises(ValueError):
        build(tmp_path, base, source, out, set())
    assert not out.exists()


def test_jpeg_change_still_matches_holdout(tmp_path: Path) -> None:
    base, source, out, rows = fixture(tmp_path)
    write_csv(source, rows)
    with Image.open(tmp_path / rows[1]["file"]) as frame:
        frame.save(tmp_path / "kept.jpg", quality=93)
    report = build(tmp_path, base, source, out, {"suspect.jpg"})
    assert report["train_added"] == 0
    assert report["exclusion_counts"]["near_duplicate"] == 1
