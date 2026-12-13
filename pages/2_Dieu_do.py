
"""M2 - Lệnh sản xuất và điều độ cho xưởng may áo sơ mi."""

from datetime import date

import streamlit as st

from db.database import query_df
from services import planning as P
from ui import require_role, show_error



st.title("M2 - Lệnh sản xuất và điều độ")
st.caption("Đề tài CD03 - May áo sơ mi")


# =========================================================
# 1. ĐƠN HÀNG MỚI - TẠO LỆNH SẢN XUẤT
# =========================================================

st.header("1. Đơn hàng mới")

try:
    orders = query_df("""
        SELECT
            d.ma_dh,
            d.ma_san_pham,
            s.ten_san_pham,
            d.so_luong,
            d.ngay_dat,
            d.ngay_giao,
            d.trang_thai
        FROM don_hang d
        LEFT JOIN san_pham s
            ON s.ma_san_pham = d.ma_san_pham
        WHERE LOWER(TRIM(d.trang_thai)) = 'mới'
        ORDER BY d.ngay_dat, d.ma_dh
    """)

    if orders.empty:
        st.info("Không còn đơn hàng mới cần tạo lệnh.")
    else:
        st.dataframe(orders, use_container_width=True, hide_index=True)

        selected_order = st.selectbox(
            "Chọn đơn hàng cần tạo lệnh",
            options=orders["ma_dh"].tolist(),
            key="m2_order_create",
        )

        if st.button("Tạo lệnh sản xuất", type="primary"):
            result = show_error(P.create_work_order, selected_order)
            if result:
                st.success(f"Đã tạo lệnh sản xuất: {result}")
                st.rerun()

except Exception as error:
    st.error(f"Không thể tải danh sách đơn hàng: {error}")


# =========================================================
# 2. DANH SÁCH LỆNH SẢN XUẤT
# =========================================================

st.divider()
st.header("2. Danh sách lệnh sản xuất")

try:
    work_orders = query_df("""
        SELECT
            l.ma_lsx,
            l.ma_dh,
            l.ma_san_pham,
            s.ten_san_pham,
            l.so_luong_ke_hoach,
            l.trang_thai,
            d.ngay_dat,
            d.ngay_giao
        FROM lenh_san_xuat l
        LEFT JOIN san_pham s
            ON s.ma_san_pham = l.ma_san_pham
        LEFT JOIN don_hang d
            ON d.ma_dh = l.ma_dh
        ORDER BY d.ngay_giao, l.ma_lsx
    """)

    if work_orders.empty:
        st.info("Chưa có lệnh sản xuất.")
    else:
        st.dataframe(
            work_orders,
            use_container_width=True,
            hide_index=True,
        )

except Exception as error:
    st.error(f"Không thể tải danh sách lệnh: {error}")


# =========================================================
# 3. SO SÁNH QUY TẮC ĐIỀU ĐỘ
# =========================================================

st.divider()
st.header("3. So sánh quy tắc điều độ")

start_day = st.date_input(
    "Ngày bắt đầu lập lịch",
    value=date.today(),
    key="m2_start_day",
)

if st.button("So sánh FIFO - EDD - SPT"):
    comparison = show_error(P.compare_rules, start_day)

    if comparison is not None:
        st.session_state["m2_comparison"] = comparison

if "m2_comparison" in st.session_state:
    st.dataframe(
        st.session_state["m2_comparison"],
        use_container_width=True,
        hide_index=True,
    )

    comparison = st.session_state["m2_comparison"]

    if not comparison.empty:
        best = comparison.sort_values(
            ["so_lenh_tre", "tong_tre_phut", "makespan_phut"]
        ).iloc[0]

        st.info(
            f"Quy tắc có kết quả tốt nhất theo tiêu chí "
            f"số lệnh trễ, tổng thời gian trễ và makespan: "
            f"{best['quy_tac']}"
        )


# =========================================================
# 4. LẬP LỊCH SẢN XUẤT
# =========================================================

st.divider()
st.header("4. Lập lịch sản xuất")

rule = st.radio(
    "Chọn quy tắc điều độ",
    options=["FIFO", "EDD", "SPT"],
    format_func=lambda value: f"{value} - {P.RULES[value]}",
    horizontal=True,
    key="m2_rule",
)

if st.button("Chạy lập lịch", type="primary"):
    result = show_error(P.schedule_orders, rule, start_day)

    if result is not None:
        plan, summary = result

        st.session_state["m2_plan"] = plan
        st.session_state["m2_summary"] = summary
        st.session_state["m2_plan_rule"] = rule

if "m2_plan" in st.session_state:
    plan = st.session_state["m2_plan"]
    summary = st.session_state["m2_summary"]

    st.subheader(
        f"Kết quả lập lịch theo quy tắc "
        f"{st.session_state.get('m2_plan_rule', '')}"
    )

    if plan.empty:
        st.info("Không có lệnh cần lập lịch.")
    else:
        st.write("Chi tiết lịch theo từng trạm:")

        st.dataframe(
            plan[
                [
                    "ma_lsx",
                    "ma_san_pham",
                    "ma_tram",
                    "ten_cong_doan",
                    "so_luong",
                    "bat_dau",
                    "ket_thuc",
                ]
            ],
            use_container_width=True,
            hide_index=True,
        )

        st.write("Tổng hợp kết quả từng lệnh:")

        st.dataframe(
            summary,
            use_container_width=True,
            hide_index=True,
        )

        # Biểu đồ Gantt
        try:
            import plotly.express as px

            gantt = px.timeline(
                plan,
                x_start="bat_dau",
                x_end="ket_thuc",
                y="ma_tram",
                color="ma_lsx",
                hover_data=[
                    "ma_san_pham",
                    "ten_cong_doan",
                    "so_luong",
                ],
                title="Biểu đồ Gantt - Lịch sản xuất áo sơ mi",
            )

            gantt.update_yaxes(autorange="reversed")
            gantt.update_layout(
                xaxis_title="Thời gian",
                yaxis_title="Trạm sản xuất",
                legend_title="Lệnh sản xuất",
            )

            st.plotly_chart(gantt, use_container_width=True)

        except ImportError:
            st.warning(
                "Chưa cài Plotly nên chưa hiển thị biểu đồ Gantt. "
                "Bảng lịch sản xuất vẫn sử dụng được."
            )

        if st.button("Lưu lịch sản xuất", type="primary"):
            saved = show_error(P.save_schedule, plan)

            if saved:
                st.success("Đã lưu lịch và cập nhật trạng thái lệnh.")
                st.rerun()


# =========================================================
# 5. NHU CẦU VẬT TƯ
# =========================================================

st.divider()
st.header("5. Nhu cầu vật tư")

try:
    scheduled_orders = query_df("""
        SELECT
            ma_lsx,
            ma_dh,
            ma_san_pham,
            so_luong_ke_hoach,
            trang_thai
        FROM lenh_san_xuat
        WHERE trang_thai = 'Đã lập lịch'
        ORDER BY ma_lsx
    """)

    if scheduled_orders.empty:
        st.info("Chưa có lệnh đã lập lịch.")
    else:
        selected_material_order = st.selectbox(
            "Chọn lệnh cần kiểm tra vật tư",
            options=scheduled_orders["ma_lsx"].tolist(),
            key="m2_material_order",
        )

        if st.button("Kiểm tra nhu cầu vật tư"):
            requirements = show_error(
                P.material_requirements,
                selected_material_order,
            )

            if requirements is not None:
                st.session_state["m2_requirements"] = requirements

        if "m2_requirements" in st.session_state:
            requirements = st.session_state["m2_requirements"]

            st.dataframe(
                requirements,
                use_container_width=True,
                hide_index=True,
            )

            if not requirements.empty:
                if (requirements["thieu"] > 0).any():
                    st.warning(
                        "Có vật tư chưa đủ số lượng theo kế hoạch."
                    )
                else:
                    st.success("Tồn kho đáp ứng đủ nhu cầu vật tư.")

except Exception as error:
    st.error(f"Không thể kiểm tra vật tư: {error}")


# =========================================================
# 6. PHÂN CÔNG CÔNG NHÂN VÀ PHÁT LỆNH
# =========================================================

st.divider()
st.header("6. Phân công công nhân và phát lệnh")

try:
    scheduled_orders = query_df("""
        SELECT
            ma_lsx,
            ma_san_pham,
            so_luong_ke_hoach
        FROM lenh_san_xuat
        WHERE trang_thai = 'Đã lập lịch'
        ORDER BY ma_lsx
    """)

    if scheduled_orders.empty:
        st.info("Không có lệnh đã lập lịch để phân công.")
    else:
        selected_assignment_order = st.selectbox(
            "Chọn lệnh cần phân công",
            options=scheduled_orders["ma_lsx"].tolist(),
            key="m2_assignment_order",
        )

        shift_df = query_df("""
            SELECT ma_ca
            FROM ca_lam_viec
            ORDER BY ma_ca
        """)

        if shift_df.empty:
            st.warning("Chưa có dữ liệu ca làm việc.")
        else:
            shift = st.selectbox(
                "Chọn ca làm việc",
                options=shift_df["ma_ca"].tolist(),
                key="m2_shift",
            )

            assignment_day = st.date_input(
                "Ngày phân công",
                value=date.today(),
                key="m2_assignment_day",
            )

            if st.button("Tự động phân công công nhân"):
                assigned = show_error(
                    P.auto_assign,
                    selected_assignment_order,
                    shift,
                    assignment_day,
                )

                if assigned is not None:
                    st.session_state["m2_assignments"] = assigned
                    st.success("Đã thực hiện phân công công nhân.")

            if "m2_assignments" in st.session_state:
                st.subheader("Kết quả phân công")

                st.dataframe(
                    st.session_state["m2_assignments"],
                    use_container_width=True,
                    hide_index=True,
                )

            if st.button("Phát lệnh sản xuất", type="primary"):
                released = show_error(
                    P.release_order,
                    selected_assignment_order,
                )

                if released:
                    st.success(
                        f"Đã phát lệnh sản xuất {selected_assignment_order}."
                    )
                    st.rerun()

except Exception as error:
    st.error(f"Lỗi phân công hoặc phát lệnh: {error}")


st.divider()
st.caption(
    "M2 - Lệnh sản xuất và điều độ | "
    "Đề tài CD03 - Xưởng may áo sơ mi"
)
"""M2 - Lập lịch điều độ và biểu đồ Gantt."""

from datetime import date

import plotly.express as px
import streamlit as st

from db.database import query_df
from services import planning as P
from ui import require_role, show_error


st.title("2. Lập lịch điều độ")

col1, col2 = st.columns([1, 2])
with col1:
    start_day = st.date_input(
        "Ngày bắt đầu sản xuất",
        value=date(2026, 11, 10),
        key="dd_start_day",
    )
with col2:
    rule = st.radio(
        "Quy tắc điều độ",
        options=["FIFO", "EDD", "SPT"],
        format_func=lambda r: f"{r} - {P.RULES[r]}",
        horizontal=True,
        key="dd_rule",
    )

st.subheader("So sánh ba quy tắc điều độ")
comp_df = show_error(P.compare_rules, start_day)
if comp_df is not None and not comp_df.empty:
    st.dataframe(comp_df, use_container_width=True, hide_index=True)

plan_res = show_error(P.schedule_orders, rule, start_day)
if plan_res is not None:
    plan, summary = plan_res
    st.subheader(f"Lịch sản xuất theo {rule}")
    st.caption("Trục dọc là trạm; màu sắc đại diện cho từng lệnh sản xuất.")

    if plan.empty:
        st.info("Không có lệnh ở trạng thái Mới tạo hoặc Đã lập lịch.")
    else:
        fig = px.timeline(
            plan,
            x_start="bat_dau",
            x_end="ket_thuc",
            y="ma_tram",
            color="ma_lsx",
            hover_data=["ma_san_pham", "ten_cong_doan", "so_luong", "start_min", "end_min"],
            category_orders={"ma_tram": ["T5", "T4", "T3", "T2", "T1"]},
        )
        fig.update_layout(
            xaxis_title="Thời gian",
            yaxis_title="Trạm",
            legend_title="Lệnh sản xuất",
            height=420,
        )
        st.plotly_chart(fig, use_container_width=True)

        with st.expander("Bảng chi tiết lịch & tổng hợp lệnh"):
            st.dataframe(plan, use_container_width=True, hide_index=True)
            st.dataframe(summary, use_container_width=True, hide_index=True)

        if st.button("Lưu lịch sản xuất", type="primary"):
            err = show_error(P.save_schedule, plan)
            if err is None:
                st.success("Đã lưu lịch và chuyển trạng thái lệnh sang Đã lập lịch.")
                st.rerun()
                
