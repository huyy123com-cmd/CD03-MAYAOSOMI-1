
"""M7 Dashboard KPI."""

import os
import tempfile

import pandas as pd
import streamlit as st

from services import equipment as E
from services import kpi as K
from ui import require_role, show_error

st.set_page_config(page_title="Dashboard", layout="wide")
require_role("Quản đốc")

st.title("M7 – Dashboard KPI")

# -------------------- 1. KPI tổng hợp --------------------

st.subheader("1. Các chỉ số sản xuất")

summary = show_error(K.kpi_summary)

if isinstance(summary, dict):
    c1, c2, c3, c4 = st.columns(4)

    c1.metric(
        "Thành phẩm đạt",
        f"{summary['thanh_pham_dat']:,}"
    )

    c2.metric(
        "Tỷ lệ lỗi",
        (
            f"{summary['ty_le_loi']:.1%}"
            if summary["ty_le_loi"] is not None else "N/A"
        )
    )

    c3.metric(
        "Giao đúng hạn",
        (
            f"{summary['ty_le_dung_han']:.1%}"
            if summary["ty_le_dung_han"] is not None else "N/A"
        )
    )

    c4.metric(
        "Lead time trung bình",
        (
            f"{summary['lead_time_tb_phut']:.1f} phút"
            if summary["lead_time_tb_phut"] is not None else "N/A"
        )
    )

st.divider()

# -------------------- 2. Trạng thái lệnh sản xuất --------------------

st.subheader("2. Tình trạng lệnh sản xuất")

if isinstance(summary, dict):
    status_data = summary["lenh_theo_trang_thai"]

    if status_data:
        status_df = pd.DataFrame(
            list(status_data.items()),
            columns=["Trạng thái", "Số lệnh"]
        ).set_index("Trạng thái")

        st.bar_chart(status_df, use_container_width=True)
    else:
        st.info("Chưa có lệnh sản xuất.")

st.divider()

# -------------------- 3. OEE theo trạm --------------------

st.subheader("3. Hiệu suất thiết bị theo trạm")

start, end = E.production_window()

if start and end:
    oee_data = show_error(E.oee_all, start, end)

    if isinstance(oee_data, pd.DataFrame) and not oee_data.empty:
        st.dataframe(
            oee_data.style.format({
                "ke_hoach_phut": "{:.1f}",
                "dung_phut": "{:.1f}",
                "A": "{:.1%}",
                "P": "{:.1%}",
                "Q": "{:.1%}",
                "OEE": "{:.1%}"
            }),
            use_container_width=True,
            hide_index=True
        )

        oee_chart = oee_data.set_index("ma_tram")[
            ["OEE"]
        ] * 100

        st.bar_chart(oee_chart, use_container_width=True)
    elif isinstance(oee_data, pd.DataFrame):
        st.info("Chưa có dữ liệu OEE.")
else:
    st.info("Chưa có nhật ký công đoạn để xác định khoảng thời gian sản xuất.")

st.divider()

# -------------------- 4. Kết quả lệnh sản xuất --------------------

st.subheader("4. Kết quả thực hiện đơn hàng")

results = show_error(K.order_results)

if isinstance(results, pd.DataFrame):
    if results.empty:
        st.info("Chưa có lệnh sản xuất hoàn thành.")
    else:
        display = results.copy()
        display["dung_han"] = display["dung_han"].map(
            {True: "Đúng hạn", False: "Trễ hạn"}
        )

        st.dataframe(
            display,
            use_container_width=True,
            hide_index=True
        )

st.divider()

# -------------------- 5. Xuất báo cáo ERP --------------------

st.subheader("5. Xuất báo cáo về ERP")

st.write(
    "Xuất kết quả sản xuất và lượng vật tư đã xuất dùng "
    "theo từng lệnh sản xuất thành tệp CSV."
)

if st.button("Tạo báo cáo ERP", type="primary"):
    with tempfile.TemporaryDirectory() as temp_dir:
        file_path = os.path.join(temp_dir, "bao_cao_erp_cd03.csv")

        result = show_error(K.export_erp_report, file_path)

        if result:
            with open(file_path, "rb") as file:
                csv_data = file.read()

            st.download_button(
                label="Tải báo cáo ERP CSV",
                data=csv_data,
                file_name="bao_cao_erp_cd03.csv",
                mime="text/csv"
            )
