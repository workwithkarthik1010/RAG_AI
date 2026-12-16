import pytest

from app.knowledge import extract_csv, extract_file, validate_file


def test_csv_upload_validation_and_row_extraction():
    source_type, mime_type = validate_file(
        "restaurant-menu.CSV",
        "application/vnd.ms-excel",
        len(b"Item,Price\nVeg Biryani,180\n"),
    )
    assert (source_type, mime_type) == ("csv", "text/csv")

    segments = extract_file(
        source_type,
        b"\xef\xbb\xbfItem,Price\r\nVeg Biryani,180\r\nChicken Biryani,220\r\n",
    )
    assert [segment.text for segment in segments] == [
        "Item | Price",
        "Veg Biryani | 180",
        "Chicken Biryani | 220",
    ]
    assert [segment.source_location for segment in segments] == [
        "row 1",
        "row 2",
        "row 3",
    ]


@pytest.mark.parametrize("content", [b"", b"\xef\xbb\xbf \r\n"])
def test_csv_rejects_empty_content(content):
    with pytest.raises(ValueError, match="no readable text"):
        extract_csv(content)


def test_csv_rejects_non_utf8_content():
    with pytest.raises(ValueError, match="UTF-8"):
        extract_csv(b"Item,Price\nVeg,\xff")
