# Tests of helpers of charts

import pandas as pd

from src.charts import format_number, get_errors_year_labels, get_year_label, get_year_labels, get_year_labels_order, get_years_text


def test_year_labels_are_integers_and_null():
    assert get_year_labels(pd.Series([2023.0, None, 2022.0])).tolist() == ["2023", "NULL", "2022"]


def test_year_labels_order_null_first():
    assert get_year_labels_order(["2024", "NULL", "2022", "2024"]) == ["NULL", "2022", "2024"]


def test_errors_with_polluted_order_date_are_in_null_year():
    df_errors = pd.DataFrame({
        "LoadYear": [2025, 2025, 2024, None],
        "ColumnName": ["OrderDate", "Country", "OrderDate", "Quantity"],
    })

    assert get_errors_year_labels(df_errors).tolist() == ["NULL", "2025", "NULL", "NULL"]


def test_year_label_of_empty_year_is_null():
    assert get_year_label(None) == "NULL"
    assert get_year_label("2024") == "2024"


def test_years_text_shows_null_not_none():
    assert get_years_text(["2024", "2023", "2022", None]) == "(2024,2023,2022,NULL)"


def test_format_number_separates_thousands_with_space():
    # Non-breaking space, so number is not split into two lines
    assert format_number(2345.678) == "2\u00a0345.68"
    assert format_number(1234567, 0) == "1\u00a0234\u00a0567"
    assert format_number(-91768, 0) == "-91\u00a0768"
    assert format_number(999.5) == "999.50"
