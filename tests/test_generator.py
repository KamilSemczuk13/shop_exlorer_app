# Tests of data generator (every test works on temporary copy of original db)

import hashlib
import random
import sqlite3

import pandas as pd
import pytest

from config import (
    BEST_PERFORMANCE,
    CLEAN_DATA,
    DB_PATH,
    ERROR_TYPES,
    MIN_SALE,
    RAW_DATA,
    TOTAL_SALES,
    WORST_PERFORMANCE,
)
from src.generator_config import (
    ERR_BAD_DATE,
    ERR_FAKE_NULL,
    ERR_INCONSISTENT,
    ERR_NULL,
    ERR_OUT_OF_RANGE,
)
from src.db import set_db_path
from src.queries import (
    get_client_categories_dict_raw_and_clean,
    get_client_data_sales_across_years,
    get_specyfic_client_data,
    get_top_performance_countries_raw_and_clean,
    get_top_perfromance_categories,
    get_top_perfromance_customers,
    get_top_perfromance_products,
    get_years_filter_from_data,
)
from src.generator import (
    CATEGORIES,
    COUNTRIES,
    ensure_mutable_db,
    generate_customers,
    generate_orders,
    generate_products,
    get_dirty_value,
    get_errors_log,
    get_errors_per_year,
    get_next_id_number,
    get_runs_log,
    get_tables_counts,
    get_unique_customer_name,
    get_unusable_error_types,
)
from src.transform import get_mapped_categories_df, get_mapped_countries_df


@pytest.fixture
def db(tmp_path):
    db_path=str(tmp_path/"db_shop_mutable.db")
    ensure_mutable_db(DB_PATH, db_path)
    return db_path


# Seed 42 is not used, customers of original db are names drawn with it (every draw would be skipped)
def rng():
    return random.Random(2026)


def query(db_path, sql):
    with sqlite3.connect(db_path) as conn:
        return conn.execute(sql).fetchall()


def file_hash(path):
    with open(path, "rb") as file:
        return hashlib.md5(file.read()).hexdigest()


### Mutable db

def test_mutable_db_is_copy_of_original(db):
    assert file_hash(db)==file_hash(DB_PATH)


def test_mutable_db_is_not_overwritten_when_exists(db):
    generate_customers(db, 3, 0, ERROR_TYPES, rng())
    hash_before=file_hash(db)

    ensure_mutable_db(DB_PATH, db)

    assert file_hash(db)==hash_before


def test_original_db_is_never_changed(db):
    hash_before=file_hash(DB_PATH)

    generate_customers(db, 5, 0.5, ERROR_TYPES, rng())
    generate_products(db, 5, 0.5, ERROR_TYPES, rng())
    generate_orders(db, 5, 0.5, ERROR_TYPES, rng())

    assert file_hash(DB_PATH)==hash_before


### Ids

def test_next_id_number(db):
    with sqlite3.connect(db) as conn:
        assert get_next_id_number(conn, "Customers", "CustomerID", "C")==60
        assert get_next_id_number(conn, "Products", "ProductID", "P")==51


def test_generated_ids_continue_numbering(db):
    generate_customers(db, 2, 0, ERROR_TYPES, rng())
    generate_products(db, 1, 0, ERROR_TYPES, rng())

    assert query(db, "SELECT CustomerID FROM Customers WHERE CustomerID>'C059' ORDER BY 1")==[("C060",), ("C061",)]
    assert query(db, "SELECT ProductID FROM Products WHERE ProductID>'P050'")==[("P051",)]


def test_generating_twice_appends_records(db):
    first=generate_customers(db, 3, 0, ERROR_TYPES, rng())
    second=generate_customers(db, 4, 0, ERROR_TYPES, random.Random(7))

    inserted=first["inserted"]+second["inserted"]

    assert second["inserted"]>0
    assert query(db, "SELECT count(*) FROM Customers")==[(59+inserted,)]
    assert query(db, "SELECT count(DISTINCT CustomerID) FROM Customers")==[(59+inserted,)]


### Records with name that already exists are not inserted

def test_customer_with_existing_name_is_skipped(db, monkeypatch):
    # Only one name to draw: first record is inserted, every next one has existing name
    monkeypatch.setattr("src.generator.FIRST_NAMES", ["Zbigniew"])
    monkeypatch.setattr("src.generator.LAST_NAMES", ["Testowy"])

    first=generate_customers(db, 3, 0, ERROR_TYPES, rng())
    second=generate_customers(db, 3, 0, ERROR_TYPES, rng())

    assert (first["inserted"], first["skipped"])==(1, 2)
    assert (second["inserted"], second["skipped"])==(0, 3)
    assert query(db, "SELECT count(*) FROM Customers")==[(59+1,)]


def test_customer_name_is_compared_without_case_and_spaces(db, monkeypatch):
    with sqlite3.connect(db) as conn:
        conn.execute("UPDATE Customers SET FirstName=' JAN ', LastName='kowal' WHERE CustomerID='C001'")
    monkeypatch.setattr("src.generator.FIRST_NAMES", ["Jan"])
    monkeypatch.setattr("src.generator.LAST_NAMES", ["Kowal"])

    result=generate_customers(db, 2, 1, ERROR_TYPES, rng())

    assert (result["inserted"], result["skipped"], result["polluted"])==(0, 2, 0)
    assert get_errors_log(db).empty


def test_customer_name_is_drawn_again_when_it_exists(monkeypatch):
    # First draw gives existing name, next draws can give the other first name
    monkeypatch.setattr("src.generator.FIRST_NAMES", ["Jan", "Anna"])
    monkeypatch.setattr("src.generator.LAST_NAMES", ["Kowal"])
    draws=iter(["Jan", "Kowal", "Jan", "Kowal", "Anna", "Kowal"])
    monkeypatch.setattr(random.Random, "choice", lambda self, seq: next(draws))

    assert get_unique_customer_name(random.Random(), {"jan kowal"}) == ("Anna", "Kowal")


def test_customer_name_is_none_after_five_existing_draws(monkeypatch):
    monkeypatch.setattr("src.generator.FIRST_NAMES", ["Jan", "Anna"])
    monkeypatch.setattr("src.generator.LAST_NAMES", ["Kowal"])
    draws=iter(["Jan", "Kowal"]*5+["Anna", "Kowal"])
    monkeypatch.setattr(random.Random, "choice", lambda self, seq: next(draws))

    # Sixth draw would be unique, but generator stops after 5 attempts
    assert get_unique_customer_name(random.Random(), {"jan kowal"}) is None


def test_product_with_existing_name_gets_number(db, monkeypatch):
    # Camera, Camera 2 and Camera 3 are in original db
    monkeypatch.setattr("src.generator.PRODUCTS_BY_CATEGORY", {category: (["Camera"], 1, 2) for category in CATEGORIES})

    result=generate_products(db, 3, 0, ERROR_TYPES, rng())
    generate_products(db, 1, 0, ERROR_TYPES, rng())

    assert result["inserted"]==3
    assert query(db, "SELECT ProductName FROM Products WHERE ProductID>'P050' ORDER BY ProductID")==[
        ("Camera 4",), ("Camera 5",), ("Camera 6",), ("Camera 7",)
    ]


def test_product_number_is_compared_without_case(db, monkeypatch):
    with sqlite3.connect(db) as conn:
        conn.execute("UPDATE Products SET ProductName=' CAMERA 4 ' WHERE ProductID='P001'")
    monkeypatch.setattr("src.generator.PRODUCTS_BY_CATEGORY", {category: (["Camera"], 1, 2) for category in CATEGORIES})

    generate_products(db, 1, 0, ERROR_TYPES, rng())

    assert query(db, "SELECT ProductName FROM Products WHERE ProductID='P051'")==[("Camera 5",)]


def test_generated_names_are_unique(db):
    generate_customers(db, 50, 0, ERROR_TYPES, rng())
    generate_products(db, 30, 0, ERROR_TYPES, rng())

    new_customers=query(db, '''
        SELECT count(*), count(DISTINCT lower(FirstName || ' ' || LastName)) FROM Customers
        WHERE lower(FirstName || ' ' || LastName) IN (SELECT lower(FirstName || ' ' || LastName) FROM Customers WHERE CustomerID>'C059')
    ''')[0]
    new_products=query(db, '''
        SELECT count(*), count(DISTINCT lower(ProductName)) FROM Products
        WHERE lower(ProductName) IN (SELECT lower(ProductName) FROM Products WHERE ProductID>'P050')
    ''')[0]

    # Every generated name is only once in db (also not the same as in original records)
    assert new_customers[0]==new_customers[1]
    assert new_products[0]==new_products[1]


### Clean records (pollution 0%)

def test_no_pollution_gives_no_errors(db):
    generate_customers(db, 10, 0, ERROR_TYPES, rng())
    generate_products(db, 10, 0, ERROR_TYPES, rng())
    result=generate_orders(db, 10, 0, ERROR_TYPES, rng())

    assert result["polluted"]==0
    assert get_errors_log(db).empty


def test_clean_customers_have_correct_country(db):
    generate_customers(db, 20, 0, ERROR_TYPES, rng())

    countries=query(db, "SELECT DISTINCT Country FROM Customers WHERE CustomerID>'C059'")

    assert {country for (country,) in countries}<=set(COUNTRIES)


def test_clean_orders_have_valid_dates_and_values(db):
    generate_orders(db, 20, 0, ERROR_TYPES, rng())

    assert query(db, "SELECT count(*) FROM Orders WHERE OrderID>'O4141' AND strftime('%Y', OrderDate) IS NULL")==[(0,)]
    assert query(db, '''
        SELECT count(*) FROM OrderDetails
        WHERE OrderDetailID>'OD4184' AND (Quantity<=0 OR UnitPrice IS NULL OR UnitPrice<=0)
    ''')==[(0,)]


def test_orders_reference_existing_records(db):
    generate_orders(db, 30, 0.5, ERROR_TYPES, rng())

    assert query(db, '''
        SELECT count(*) FROM Orders o LEFT JOIN Customers c ON c.CustomerID=o.CustomerID WHERE c.CustomerID IS NULL
    ''')==[(0,)]
    assert query(db, '''
        SELECT count(*) FROM OrderDetails od LEFT JOIN Orders o ON o.OrderID=od.OrderID WHERE o.OrderID IS NULL
    ''')==[(0,)]
    assert query(db, '''
        SELECT count(*) FROM OrderDetails od LEFT JOIN Products p ON p.ProductID=od.ProductID WHERE p.ProductID IS NULL
    ''')==[(0,)]


def test_orders_need_customers_and_products(db):
    with sqlite3.connect(db) as conn:
        conn.execute("DELETE FROM Customers")

    with pytest.raises(ValueError, match="Generate customers and products first"):
        generate_orders(db, 5, 0, ERROR_TYPES, rng())

    assert query(db, "SELECT count(*) FROM Orders")==[(186,)]


### Polluted records

def test_full_pollution_pollutes_every_record(db):
    result=generate_customers(db, 10, 1, ERROR_TYPES, rng())

    assert result["polluted"]==10
    assert len(get_errors_log(db))==10


def test_only_chosen_error_types_are_inserted(db):
    generate_orders(db, 30, 1, [ERR_BAD_DATE], rng())

    df_errors=get_errors_log(db)

    assert set(df_errors["ErrorType"])=={ERR_BAD_DATE}
    assert set(df_errors["ColumnName"])=={"OrderDate"}


def test_error_type_that_does_not_fit_table_inserts_nothing(db):
    # Out of range values are only in OrderDetails
    result=generate_customers(db, 10, 1, [ERR_OUT_OF_RANGE], rng())

    assert result["polluted"]==0


def test_log_has_true_and_dirty_value_like_in_db(db):
    generate_customers(db, 10, 1, [ERR_INCONSISTENT], rng())

    for _, error in get_errors_log(db).iterrows():
        (country,)=query(db, f"SELECT Country FROM Customers WHERE CustomerID='{error['RecordID']}'")[0]

        assert country==error["DirtyValue"]
        assert error["TrueValue"] in COUNTRIES


def test_tables_counts(db):
    generate_products(db, 4, 0, ERROR_TYPES, rng())

    df=get_tables_counts(db).set_index("Table")["Rows"]

    assert df["Products"]==54
    assert df["Customers"]==59


### Year of data delivery and runs log

def test_orders_are_in_year_of_data_delivery(db):
    generate_orders(db, 30, 0, ERROR_TYPES, rng(), load_year=2023)

    years=query(db, "SELECT DISTINCT strftime('%Y', OrderDate) FROM Orders WHERE OrderID>'O4141'")

    assert years==[("2023",)]


def test_orders_are_not_before_registration(db):
    generate_customers(db, 10, 0, ERROR_TYPES, rng(), load_year=2024)
    generate_orders(db, 50, 0, ERROR_TYPES, rng(), load_year=2024)

    assert query(db, '''
        SELECT count(*) FROM Orders o INNER JOIN Customers c ON c.CustomerID=o.CustomerID
        WHERE o.OrderID>'O4141' AND o.OrderDate<c.RegistrationDate
    ''')==[(0,)]


def test_customers_are_registered_in_year_of_data_delivery(db):
    generate_customers(db, 10, 0, ERROR_TYPES, rng(), load_year=2022)

    assert query(db, "SELECT DISTINCT strftime('%Y', RegistrationDate) FROM Customers WHERE CustomerID>'C059'")==[("2022",)]


def test_orders_need_customers_registered_before_end_of_year(db):
    with pytest.raises(ValueError, match="No customers registered before end of 2021"):
        generate_orders(db, 5, 0, ERROR_TYPES, rng(), load_year=2021)


def test_every_run_is_saved_even_without_errors(db):
    first=generate_customers(db, 3, 0, ERROR_TYPES, rng(), load_year=2023)
    second=generate_orders(db, 4, 0.5, ERROR_TYPES, rng(), load_year=2024)

    df_runs=get_runs_log(db).set_index("RunID")

    assert second["run_id"]==first["run_id"]+1
    assert df_runs.loc[first["run_id"], "PollutedRows"]==0
    assert df_runs.loc[second["run_id"], "LoadYear"]==2024
    assert df_runs.loc[second["run_id"], "PollutionLevel"]==0.5
    assert df_runs.loc[second["run_id"], "InsertedRows"]==second["inserted"]


def test_orders_and_order_details_have_separate_runs(db):
    result=generate_orders(db, 10, 1, ERROR_TYPES, rng(), load_year=2024)

    df_runs=get_runs_log(db).set_index("RunID")
    df_errors=get_errors_log(db)

    assert result["details_run_id"]==result["run_id"]+1
    assert df_runs.loc[result["run_id"], ["TableName", "InsertedRows", "PollutedRows"]].tolist()==["Orders", 10, result["polluted"]]
    assert df_runs.loc[result["details_run_id"], ["TableName", "InsertedRows", "PollutedRows"]].tolist()==[
        "OrderDetails", result["inserted_details"], result["polluted_details"]
    ]
    # Errors of every table are saved with run of this table
    assert set(df_errors[df_errors["TableName"]=="Orders"]["RunID"])=={result["run_id"]}
    assert set(df_errors[df_errors["TableName"]=="OrderDetails"]["RunID"])=={result["details_run_id"]}
    assert result["polluted"]+result["polluted_details"]==len(df_errors)


def test_errors_have_run_year_and_pollution_level(db):
    result=generate_customers(db, 5, 1, ERROR_TYPES, rng(), load_year=2022)

    df_errors=get_errors_log(db)

    assert set(df_errors["RunID"])=={result["run_id"]}
    assert set(df_errors["LoadYear"])=={2022}
    assert set(df_errors["PollutionLevel"])=={1.0}


def test_errors_per_year():
    df_runs=pd.DataFrame({
        "LoadYear":[2023, 2023, 2024, None],
        "InsertedRows":[10, 10, 50, 5],
        "PollutedRows":[1, 1, 20, 5],
    })

    df_years=get_errors_per_year(df_runs)

    # Run without year of data delivery is its own group
    assert df_years.astype({"LoadYear":object}).where(df_years.notna(), None).to_dict("records")==[
        {"LoadYear":2023, "InsertedRows":20, "PollutedRows":2, "PollutedPercent":10.0},
        {"LoadYear":2024, "InsertedRows":50, "PollutedRows":20, "PollutedPercent":40.0},
        {"LoadYear":None, "InsertedRows":5, "PollutedRows":5, "PollutedPercent":100.0},
    ]


def test_errors_per_year_without_runs(db):
    # First opening of generator: no runs yet
    df_years=get_errors_per_year(get_runs_log(db))

    assert df_years.empty
    assert "PollutedPercent" in df_years.columns


def test_old_errors_table_gets_new_columns(db):
    # First version of the table, before RunID, LoadYear and PollutionLevel
    with sqlite3.connect(db) as conn:
        conn.execute('''
            CREATE TABLE Data_Quality_Errors (
                ErrorID INTEGER PRIMARY KEY AUTOINCREMENT, TableName TEXT, RecordID TEXT, ColumnName TEXT,
                TrueValue TEXT, DirtyValue TEXT, ErrorType TEXT, CreatedAt TEXT
            )
        ''')
        conn.execute("INSERT INTO Data_Quality_Errors (TableName, RecordID) VALUES ('Customers', 'C001')")

    assert get_errors_log(db)["RunID"].isna().all()

    generate_customers(db, 3, 1, ERROR_TYPES, rng(), load_year=2025)

    df_errors=get_errors_log(db)
    assert len(df_errors)==4
    assert df_errors["LoadYear"].tolist().count(2025)==3


def test_reading_logs_does_not_change_original_db():
    hash_before=file_hash(DB_PATH)

    assert get_errors_log(DB_PATH).empty
    assert get_runs_log(DB_PATH).empty
    assert file_hash(DB_PATH)==hash_before


### App connected to mutable db: clean data does not show inserted errors

@pytest.fixture
def connected_db(db):
    # App queries use tmp mutable db, after test original db again
    set_db_path(db)
    yield db
    set_db_path(DB_PATH)


def test_clean_data_has_no_values_out_of_range(connected_db):
    generate_orders(connected_db, 40, 1, [ERR_OUT_OF_RANGE], rng())
    years=get_years_filter_from_data(CLEAN_DATA)

    for get_top in [get_top_perfromance_products, get_top_perfromance_categories]:
        df_clean=get_top(WORST_PERFORMANCE, years, MIN_SALE, CLEAN_DATA)
        df_raw=get_top(WORST_PERFORMANCE, years, MIN_SALE, RAW_DATA)

        assert (df_clean["TotalSales"]>0).all(), get_top.__name__
        assert (df_raw["TotalSales"]<=0).any(), get_top.__name__


@pytest.mark.parametrize("data_version", [CLEAN_DATA, RAW_DATA])
def test_top_performance_sums_only_chosen_year(connected_db, data_version):
    # Customer with orders in 2 years: sales of 2023 can not have orders of 2024
    with sqlite3.connect(connected_db) as conn:
        conn.execute("INSERT INTO Customers VALUES ('C900', 'Test', 'Client', 't@example.com', 'Poland', '2022-01-01')")
        conn.execute("INSERT INTO Orders VALUES ('O9001', 'C900', '2023-05-05', 0)")
        conn.execute("INSERT INTO Orders VALUES ('O9002', 'C900', '2024-05-05', 0)")
        conn.execute("INSERT INTO OrderDetails VALUES ('OD9001', 'O9001', 'P001', 1, 100000.0)")
        conn.execute("INSERT INTO OrderDetails VALUES ('OD9002', 'O9002', 'P001', 1, 200000.0)")

    for year, expected in [("2023", 100000.0), ("2024", 200000.0)]:
        df=get_top_perfromance_customers(BEST_PERFORMANCE, [year], TOTAL_SALES, data_version)
        sales=df.set_index("FullName")["TotalSales"]

        assert sales["Test Client"]==expected, year


def test_clean_categories_have_no_empty_category(connected_db):
    generate_products(connected_db, 20, 1, [ERR_NULL, ERR_FAKE_NULL], rng())
    # Orders with every product, so polluted products have sales
    with sqlite3.connect(connected_db) as conn:
        products=[row[0] for row in conn.execute("SELECT ProductID FROM Products WHERE ProductID>'P050'")]
        conn.execute("INSERT INTO Orders VALUES ('O9001', 'C001', '2024-05-05', 0)")
        conn.executemany("INSERT INTO OrderDetails VALUES (?, 'O9001', ?, 1, 100.0)", [(f"OD9{i:03d}", p) for i, p in enumerate(products)])

    years=get_years_filter_from_data(CLEAN_DATA)
    df_clean=get_top_perfromance_categories(WORST_PERFORMANCE, years, TOTAL_SALES, CLEAN_DATA)
    df_raw=get_top_perfromance_categories(WORST_PERFORMANCE, years, TOTAL_SALES, RAW_DATA)

    assert set(df_clean["Category_mapped"])=={"Audio", "Electronics", "Photo", "Tablets", "Wearables"}
    assert df_clean["RankedCategorysBySales"].tolist()==[1, 2, 3, 4, 5]
    # Raw data still shows empty categories
    raw_categories=df_raw["Category_mapped"]
    assert raw_categories.isna().any() or raw_categories.astype(str).str.strip().str.lower().isin(["", "null", "none"]).any()


def test_clean_data_has_no_impossible_dates(connected_db):
    generate_orders(connected_db, 40, 1, [ERR_BAD_DATE], rng())
    customer_ids=[row[0] for row in query(connected_db, "SELECT CustomerID FROM Orders WHERE OrderID>'O4141'")]
    clients=[row[0] for row in query(connected_db, f'''
        SELECT DISTINCT FirstName || ' ' || LastName FROM Customers WHERE CustomerID IN ({",".join(f"'{c}'" for c in customer_ids)})
    ''')]

    years=get_years_filter_from_data(CLEAN_DATA)
    assert None not in years

    for client in clients:
        df=get_client_data_sales_across_years(years, client, CLEAN_DATA)
        assert df["OrderYear"].notna().all(), client


### Dirty values: cleaning has to recover true value (or remove the record)

@pytest.mark.parametrize("true_country", COUNTRIES)
def test_inconsistent_country_is_recovered_by_cleaning(true_country):
    for seed in range(20):
        dirty=get_dirty_value(random.Random(seed), "Country", true_country, ERR_INCONSISTENT)
        df=get_mapped_countries_df(pd.DataFrame({"Country":[dirty]}), CLEAN_DATA)

        assert dirty!=true_country
        assert df["Country_mapped"].iloc[0]==true_country


@pytest.mark.parametrize("true_category", ["Audio", "Electronics", "Photo", "Tablets", "Wearables"])
def test_inconsistent_category_is_recovered_by_cleaning(true_category):
    for seed in range(20):
        dirty=get_dirty_value(random.Random(seed), "Category", true_category, ERR_INCONSISTENT)
        df=get_mapped_categories_df(pd.DataFrame({"Category":[dirty]}))

        assert dirty!=true_category
        assert df["Category_mapped"].iloc[0]==true_category


def test_bad_date_gives_no_year_in_sqlite():
    for seed in range(20):
        dirty=get_dirty_value(random.Random(seed), "OrderDate", "2024-06-15", ERR_BAD_DATE)

        assert query(":memory:", f"SELECT strftime('%Y', '{dirty}')")==[(None,)]


@pytest.mark.parametrize("column, true_value", [("Quantity", 2), ("UnitPrice", 299.9)])
def test_out_of_range_value(column, true_value):
    for seed in range(20):
        assert get_dirty_value(random.Random(seed), column, true_value, ERR_OUT_OF_RANGE)<=0


def test_null_and_fake_null():
    assert get_dirty_value(rng(), "Country", "Poland", ERR_NULL) is None
    assert get_dirty_value(rng(), "Country", "Poland", ERR_FAKE_NULL).strip().lower() in {"", "null", "none"}


### Error types that generator can not insert

@pytest.mark.parametrize("name, expected", [
    ("customers", [ERR_OUT_OF_RANGE, ERR_BAD_DATE]),
    ("products", [ERR_OUT_OF_RANGE, ERR_BAD_DATE]),
    ("orders", [ERR_INCONSISTENT]),
])
def test_unusable_error_types(name, expected):
    assert get_unusable_error_types(name, [ERR_NULL, ERR_FAKE_NULL, ERR_INCONSISTENT, ERR_OUT_OF_RANGE, ERR_BAD_DATE]) == expected


def test_customers_with_only_unusable_error_types_are_not_polluted(db):
    result=generate_customers(db, 5, 1.0, [ERR_BAD_DATE], rng=rng())

    assert get_unusable_error_types("customers", [ERR_BAD_DATE]) == [ERR_BAD_DATE]
    assert result["polluted"] == 0


def test_raw_deep_dive_keeps_orders_with_impossible_date(connected_db):
    with sqlite3.connect(connected_db) as conn:
        conn.execute("INSERT INTO Customers VALUES ('C900', 'Test', 'Client', 't@example.com', 'Poland', '2022-01-01')")
        conn.execute("INSERT INTO Orders VALUES ('O9001', 'C900', '2023-05-05', 0)")
        conn.execute("INSERT INTO Orders VALUES ('O9002', 'C900', '2024-13-05', 0)")
        conn.execute("INSERT INTO OrderDetails VALUES ('OD9001', 'O9001', 'P001', 1, 100.0)")
        conn.execute("INSERT INTO OrderDetails VALUES ('OD9002', 'O9002', 'P001', 1, 50.0)")

    years=[None, "2023"]

    df_years=get_client_data_sales_across_years(years, "Test Client", RAW_DATA)
    df_months=get_specyfic_client_data(years, "Test Client", RAW_DATA)
    dict_raw, dict_clean=get_client_categories_dict_raw_and_clean("Test Client", years)

    # Raw: NULL year and month of impossible date are kept (month is shown as NULL)
    assert df_years["OrderYear"].isna().sum()==1
    assert df_months[df_months["Month"].isna()]["Month_normal"].tolist()==["NULL"]
    df_raw=pd.concat(dict_raw.values())
    assert df_raw[df_raw["Year"].isna()][["Month_mapped", "Total_Sale_Category"]].values.tolist()==[["NULL", 50.0]]

    # Clean: order with impossible date is removed
    assert get_specyfic_client_data(["2023"], "Test Client", CLEAN_DATA)["Month"].notna().all()
    assert pd.concat(dict_clean.values())["Year"].notna().all()

    # Without None in filter order with impossible date is not taken
    dict_raw, _=get_client_categories_dict_raw_and_clean("Test Client", ["2023"])
    assert pd.concat(dict_raw.values())["Year"].notna().all()


def test_raw_countries_keep_orders_with_impossible_date(connected_db):
    with sqlite3.connect(connected_db) as conn:
        conn.execute("INSERT INTO Customers VALUES ('C900', 'Test', 'Client', 't@example.com', 'Atlantis', '2022-01-01')")
        conn.execute("INSERT INTO Orders VALUES ('O9001', 'C900', '2023-05-05', 0)")
        conn.execute("INSERT INTO Orders VALUES ('O9002', 'C900', '2024-13-05', 0)")
        conn.execute("INSERT INTO OrderDetails VALUES ('OD9001', 'O9001', 'P001', 1, 100.0)")
        conn.execute("INSERT INTO OrderDetails VALUES ('OD9002', 'O9002', 'P001', 1, 50.0)")

    df_raw, df_clean=get_top_performance_countries_raw_and_clean(BEST_PERFORMANCE, [None, "2023"], TOTAL_SALES)
    df_raw_without_none, _=get_top_performance_countries_raw_and_clean(BEST_PERFORMANCE, ["2023"], TOTAL_SALES)

    # Raw: order with impossible date is counted only when None is chosen
    assert df_raw.set_index("Country_mapped")["Total_Sale"]["Atlantis"]==150.0
    assert df_raw_without_none.set_index("Country_mapped")["Total_Sale"]["Atlantis"]==100.0
    # Clean: "Atlantis" can not be mapped, order with impossible date is removed
    assert "Atlantis" not in df_clean["Country_mapped"].tolist()
