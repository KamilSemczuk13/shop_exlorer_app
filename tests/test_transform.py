# Tests of transforming data with pandas: mapping, cleaning, merging tables

import pandas as pd
import pytest

from config import AVG_SALES, BEST_PERFORMANCE, CLEAN_DATA, MAX_SALE, MIN_SALE, RAW_DATA, TOTAL_SALES, WORST_PERFORMANCE
from src.transform import (
    cleaning_data,
    get_cleaned_data,
    get_cleaned_data_mask,
    get_cleaned_data_with_count,
    get_concated_categories_df,
    get_map_month,
    get_mapped_categories_df,
    get_mapped_countries_df,
    get_merged_categories_sales_of_client,
    get_merged_top_performance_country,
    get_monthly_chart_values,
    get_not_null_mask,
    get_performance_python,
    get_rejected_rows_count,
    get_top_performance_categories_df,
    get_valid_values_df,
    get_valid_values_mask,
)


### Mapping

@pytest.mark.parametrize("month, expected", [(1, "January"), (2, "February"), (3.0, "March"), (12, "December")])
def test_map_month(month, expected):
    assert get_map_month(month) == expected


@pytest.mark.parametrize("month", [0, 13, None, "x"])
def test_map_month_unknown(month):
    assert get_map_month(month) == "Unknown"


# Every spelling of the country that exists in db_shop.db
@pytest.mark.parametrize("country, expected", [
    ("Poland", "Poland"), ("POLAND", "Poland"), ("Polska", "Poland"), ("polska", "Poland"),
    ("POLSKA", "Poland"), ("Polonia", "Poland"), ("PL", "Poland"), ("pL", "Poland"),
    ("USA", "Usa"), ("United States", "Usa"),
    ("Germany", "Germany"), ("germany", "Germany"),
    ("France", "France"), ("España", "Spain"),
    ("China", "China"), ("Chiny", "China"),
    (" poland ", "Poland"),
])
def test_mapped_countries_clean(country, expected):
    df = pd.DataFrame({"Country": [country]})

    df = get_mapped_countries_df(df, CLEAN_DATA)

    assert df["Country_mapped"].iloc[0] == expected


def test_mapped_countries_raw_keeps_original_values():
    df = pd.DataFrame({"Country": ["POLAND", "pL", "", None]})

    df = get_mapped_countries_df(df, RAW_DATA)

    assert df["Country_mapped"].tolist() == ["POLAND", "pL", "", "NULL"]


# Every spelling of the category that exists in db_shop.db
@pytest.mark.parametrize("category, expected", [
    ("Audio", "Audio"), ("audio", "Audio"),
    ("Electronics", "Electronics"), ("electronics", "Electronics"),
    ("Photo", "Photo"), ("photo", "Photo"),
    ("Tablets", "Tablets"), ("TABLETS", "Tablets"),
    ("Wearables", "Wearables"),
])
def test_mapped_categories(category, expected):
    df = pd.DataFrame({"Category": [category]})

    df = get_mapped_categories_df(df)

    assert df["Category_mapped"].iloc[0] == expected


@pytest.mark.parametrize("performance, expected", [(BEST_PERFORMANCE, False), (WORST_PERFORMANCE, True)])
def test_performance_python(performance, expected):
    assert get_performance_python(performance) == expected


### Cleaning

def test_cleaning_data_removes_nulls_and_fake_nulls():
    df = pd.DataFrame({"Country": ["Poland", None, "", "  ", "null", " NULL ", "None", "France"]})

    df = cleaning_data(df, "Country")

    assert df["Country"].tolist() == ["Poland", "France"]


def test_valid_values_removes_quantity_and_price_out_of_range():
    df = pd.DataFrame({
        "OrderDetailID": ["OD1", "OD2", "OD3", "OD4", "OD5", "OD6"],
        "Quantity": [2, 0, -3, 1, 1, 1],
        "UnitPrice": [100.0, 100.0, 100.0, -299.9, None, 50.0],
    })

    df = get_valid_values_df(df)

    assert df["OrderDetailID"].tolist() == ["OD1", "OD6"]


def test_merged_top_performance_country_clean_skips_values_out_of_range():
    tables = tables_for_countries()
    tables["orderdetails"]["Quantity"] = [1, -2, 1]

    df_clean = get_merged_top_performance_country(tables, BEST_PERFORMANCE, TOTAL_SALES, CLEAN_DATA)
    df_raw = get_merged_top_performance_country(tables_for_countries() | {"orderdetails": tables["orderdetails"]}, BEST_PERFORMANCE, TOTAL_SALES, RAW_DATA)

    # Clean: only valid order detail of Poland (100), raw: 100 + (-100)
    assert df_clean.set_index("Country_mapped")["Total_Sale"].to_dict() == {"France": 150.0, "Poland": 100.0}
    assert df_raw.set_index("Country_mapped")["Total_Sale"].to_dict() == {"France": 150.0, "PL": -100.0, "Polska": 100.0}


def test_cleaned_data_checks_every_column():
    df = pd.DataFrame({
        "CustomerID": [1, 2, 3],
        "Country": ["Poland", "France", None],
        "OrderDate": ["2023-01-01", "null", "2023-02-01"],
    })

    df = get_cleaned_data(df)

    assert df["CustomerID"].tolist() == [1]


### Counting rejected rows (df is not changed)

def df_with_nulls():
    return pd.DataFrame({
        "CustomerID": [1, 2, 3, 4],
        "Country": ["Poland", None, " NULL ", "France"],
        "OrderDate": ["2023-01-01", "2023-01-02", "none", ""],
    })


def test_not_null_mask_is_the_same_rule_as_cleaning_data():
    df = df_with_nulls()

    assert df[get_not_null_mask(df, "Country")].equals(cleaning_data(df, "Country"))


def test_cleaned_data_mask_keeps_the_same_rows_as_cleaning():
    df = df_with_nulls()

    assert df[get_cleaned_data_mask(df)].equals(get_cleaned_data(df))


def test_rejected_rows_count_does_not_remove_rows():
    df = df_with_nulls()

    # Row 2 and 3 have null country, row 3 and 4 have null date -> 3 rows removed
    assert get_rejected_rows_count(df) == 3
    assert len(df) == 4


def test_rejected_rows_count_of_values_out_of_range():
    df = pd.DataFrame({"Quantity": [2, 0, -3, 1], "UnitPrice": [100.0, 100.0, 100.0, None]})

    assert get_rejected_rows_count(df, get_valid_values_mask) == 3


def test_cleaned_data_with_count():
    df_cleaned, rejected = get_cleaned_data_with_count(df_with_nulls())

    assert df_cleaned["CustomerID"].tolist() == [1]
    assert rejected == 3


def test_rejected_rows_count_empty_df():
    assert get_rejected_rows_count(pd.DataFrame(columns=["Country"])) == 0


### Merging

def tables_for_countries():
    return {
        "customers": pd.DataFrame({"CustomerID": [1, 2, 3], "Country": ["Polska", "PL", "France"]}),
        "orders": pd.DataFrame({"CustomerID": [1, 2, 3], "OrderID": [10, 20, 30]}),
        "orderdetails": pd.DataFrame({"OrderID": [10, 20, 30], "Quantity": [1, 2, 1], "UnitPrice": [100.0, 50.0, 150.0]}),
    }


def test_merged_top_performance_country_clean_groups_spellings():
    df = get_merged_top_performance_country(tables_for_countries(), BEST_PERFORMANCE, TOTAL_SALES, CLEAN_DATA)

    assert df["Country_mapped"].tolist() == ["Poland", "France"]
    assert df["Total_Sale"].tolist() == [200.0, 150.0]
    assert df["RankedSales"].tolist() == [1.0, 2.0]


def test_merged_top_performance_country_raw_keeps_spellings():
    df = get_merged_top_performance_country(tables_for_countries(), BEST_PERFORMANCE, TOTAL_SALES, RAW_DATA)

    assert sorted(df["Country_mapped"]) == ["France", "PL", "Polska"]


def test_merged_top_performance_country_worst():
    df = get_merged_top_performance_country(tables_for_countries(), WORST_PERFORMANCE, TOTAL_SALES, CLEAN_DATA)

    assert df["Country_mapped"].tolist() == ["France", "Poland"]


# Poland has two order details (100 and 2 * 50), France one (150)
@pytest.mark.parametrize("sale, expected", [
    (TOTAL_SALES, {"Poland": 200.0, "France": 150.0}),
    (AVG_SALES, {"Poland": 100.0, "France": 150.0}),
    (MAX_SALE, {"Poland": 100.0, "France": 150.0}),
    (MIN_SALE, {"Poland": 100.0, "France": 150.0}),
])
def test_merged_top_performance_country_metric_of_sale(sale, expected):
    df = get_merged_top_performance_country(tables_for_countries(), BEST_PERFORMANCE, sale, CLEAN_DATA)

    assert df.set_index("Country_mapped")["Total_Sale"].to_dict() == expected


def test_merged_top_performance_country_ties_have_the_same_rank_like_sql():
    # Raw: Polska 100, PL 100, France 150 -> ranks 1, 2, 2
    df = get_merged_top_performance_country(tables_for_countries(), BEST_PERFORMANCE, MAX_SALE, RAW_DATA)

    assert df.set_index("Country_mapped")["RankedSales"].to_dict() == {"France": 1.0, "Polska": 2.0, "PL": 2.0}


def sales_for_categories():
    return pd.DataFrame({
        "Category": ["Audio", " audio ", "PHOTO", None, "null", "Tablets"],
        "Sale": [100.0, 50.0, 300.0, 40.0, 10.0, 150.0],
    })


def test_top_categories_clean_maps_and_skips_null_categories():
    df = get_top_performance_categories_df(sales_for_categories(), BEST_PERFORMANCE, TOTAL_SALES, CLEAN_DATA)

    assert df["Category_mapped"].tolist() == ["Photo", "Audio", "Tablets"]
    assert df["TotalSales"].tolist() == [300.0, 150.0, 150.0]
    # Ties like sql rank(): 1, 2, 2
    assert df["RankedCategorysBySales"].tolist() == [1, 2, 2]


def test_top_categories_raw_keeps_spellings_and_null():
    df = get_top_performance_categories_df(sales_for_categories(), WORST_PERFORMANCE, TOTAL_SALES, RAW_DATA)

    # Sql NULL is NULL, fake null "null" stays as text, so both are different
    assert df["Category_mapped"].tolist() == ["null", "NULL", " audio ", "Audio", "Tablets", "PHOTO"]
    assert df["RankedCategorysBySales"].tolist() == [1, 2, 3, 4, 5, 6]


@pytest.mark.parametrize("performance, expected", [(BEST_PERFORMANCE, ["Audio", "Photo"]), (WORST_PERFORMANCE, ["Photo", "Audio"])])
def test_top_categories_raw_null_sale_is_the_lowest_like_sql(performance, expected):
    # Sum of only NULL sales is NULL (not 0): last in best, first in worst
    df = pd.DataFrame({"Category": ["Audio", "Photo"], "Sale": [100.0, None]})

    df = get_top_performance_categories_df(df, performance, TOTAL_SALES, RAW_DATA)

    assert df["Category_mapped"].tolist() == expected
    assert df.set_index("Category_mapped")["TotalSales"].isna().to_dict() == {"Audio": False, "Photo": True}


def test_top_categories_only_top_10():
    df = pd.DataFrame({"Category": [f"cat{i}" for i in range(12)], "Sale": [float(i) for i in range(12)]})

    df = get_top_performance_categories_df(df, BEST_PERFORMANCE, MAX_SALE, RAW_DATA)

    assert len(df) == 10
    assert df["Category_mapped"].iloc[0] == "cat11"


def test_top_categories_empty():
    df = get_top_performance_categories_df(pd.DataFrame(columns=["Category", "Sale"]), BEST_PERFORMANCE, TOTAL_SALES, CLEAN_DATA)

    assert df.empty
    assert list(df.columns) == ["Category_mapped", "TotalSales", "RankedCategorysBySales"]


def tables_for_client_categories():
    return {
        "customers": pd.DataFrame({"CustomerID": [1], "Customer": ["Jan Kowal"]}),
        "orders": pd.DataFrame({"CustomerID": [1, 1], "OrderID": [10, 20], "Year": [2023.0, 2023.0], "Month": [3.0, 4.0]}),
        "orderdetails": pd.DataFrame({"OrderID": [10, 20], "ProductID": ["P1", "P2"], "Quantity": [1, 1], "UnitPrice": [100.0, 50.0]}),
        "products": pd.DataFrame({"ProductID": ["P1", "P2"], "Category": ["audio", None]}),
    }


def test_merged_categories_raw_shows_null_category():
    df = get_merged_categories_sales_of_client(tables_for_client_categories(), RAW_DATA)

    assert df.set_index("Category_mapped")["Total_Sale_Category"].to_dict() == {"NULL": 50.0, "audio": 100.0}


def test_merged_categories_clean_skips_null_category():
    df = get_merged_categories_sales_of_client(tables_for_client_categories(), CLEAN_DATA)

    assert df.set_index("Category_mapped")["Total_Sale_Category"].to_dict() == {"Audio": 100.0}


### Helpers for charts and accuracy

def test_monthly_chart_values_is_mean_per_year_and_month():
    df = pd.DataFrame({
        "OrderYear": [2023.0, 2023.0, 2024.0],
        "Month": [6.0, 6.0, 6.0],
        "TotalSales": [100.0, 300.0, 50.0],
        "AvgSales": [100.0, 150.0, 50.0],
    })

    df = get_monthly_chart_values(df)

    assert df["TotalSales"].tolist() == [200.0, 50.0]
    assert df["AvgSales"].tolist() == [125.0, 50.0]


def test_monthly_chart_values_keeps_empty_year():
    df = pd.DataFrame({"OrderYear": [None, 2023.0], "Month": [6.0, 6.0], "TotalSales": [1.0, 2.0], "AvgSales": [1.0, 2.0]})

    df = get_monthly_chart_values(df)

    assert len(df) == 2


def test_concated_categories_df():
    dict_df = {
        "Audio": pd.DataFrame({"Category_mapped": ["Audio"], "Total_Sale_Category": [1.0]}),
        "Photo": pd.DataFrame({"Category_mapped": ["Photo"], "Total_Sale_Category": [2.0]}),
    }

    df = get_concated_categories_df(dict_df)

    assert df["Category_mapped"].tolist() == ["Audio", "Photo"]


def test_concated_categories_df_empty_has_columns():
    df = get_concated_categories_df({})

    assert df.empty
    assert list(df.columns) == ["Category_mapped", "Year", "Month", "Total_Sale_Category"]


def test_merged_categories_raw_keeps_null_year_and_month():
    tables = tables_for_client_categories()
    tables["orders"]["Year"] = [2023.0, None]
    tables["orders"]["Month"] = [3.0, None]

    df = get_merged_categories_sales_of_client(tables, RAW_DATA)

    assert df[df["Year"].isna()][["Category_mapped", "Month_mapped", "Total_Sale_Category"]].values.tolist() == [["NULL", "NULL", 50.0]]
