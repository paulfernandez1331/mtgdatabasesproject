"""Scryfall image URI helpers for tiles / DFCs."""

from __future__ import annotations

from mtg_app.scoring import _card_image_fields, _doc_image_uris, scryfall_size_url


def test_doc_image_uris_prefers_top_level() -> None:
    doc = {
        "image_uris": {
            "small": "https://example/small.jpg",
            "normal": "https://example/normal.jpg",
            "large": "https://example/large.jpg",
        },
        "card_faces": [{"image_uris": {"normal": "https://example/face.jpg"}}],
    }
    uris = _doc_image_uris(doc)
    assert uris["normal"] == "https://example/normal.jpg"


def test_doc_image_uris_falls_back_to_front_face() -> None:
    doc = {
        "card_faces": [
            {
                "image_uris": {
                    "small": "https://example/f-small.jpg",
                    "normal": "https://example/f-normal.jpg",
                    "large": "https://example/f-large.jpg",
                }
            }
        ]
    }
    uris = _doc_image_uris(doc)
    assert uris["normal"] == "https://example/f-normal.jpg"
    fields = _card_image_fields(doc)
    assert fields["image_normal"] == "https://example/f-normal.jpg"
    assert fields["image_large"] == "https://example/f-large.jpg"
    assert fields["image"] == "https://example/f-small.jpg"


def test_card_image_fields_empty_doc() -> None:
    fields = _card_image_fields({})
    assert fields["image"] is None
    assert fields["image_normal"] is None
    assert fields["image_large"] is None


def test_scryfall_size_url_rewrites_bucket() -> None:
    src = "https://cards.scryfall.io/normal/front/4/2/abc.jpg?1"
    assert scryfall_size_url(src, "large") == (
        "https://cards.scryfall.io/large/front/4/2/abc.jpg?1"
    )
    assert scryfall_size_url(src, "small") == (
        "https://cards.scryfall.io/small/front/4/2/abc.jpg?1"
    )
    assert scryfall_size_url("", "large") == ""
    assert scryfall_size_url(None, "large") == ""
