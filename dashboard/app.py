
import sys
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

# Добавляем корень проекта для импорта оркестратора.
ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))

from orchestrator.database import Database
from orchestrator.flaky import FlakyDetector
from orchestrator.github_sync import sync_history


st.set_page_config(
    page_title="Smart Test Orchestrator",
    page_icon="📊",
    layout="wide",
)

STATUS_NAMES = {
    "SUCCESS": "Успешно",
    "SUCCESS_WITH_WARNINGS": "С предупреждениями",
    "FAILED": "Ошибка",
}

RESULT_NAMES = {
    "passed": "Успешно",
    "failed": "Ошибка",
    "skipped": "Пропущен",
}

# Единая цветовая схема аналитического интерфейса.
BLUE = "#60A5FA"
GREEN = "#22C55E"
RED = "#EF4444"
ORANGE = "#F59E0B"
GRAY = "#94A3B8"
PURPLE = "#A78BFA"

COLORS = {
    "Успешно": GREEN,
    "Ошибка": RED,
    "Пропущен": GRAY,
    "С предупреждениями": ORANGE,
    "LPT": BLUE,
    "Round Robin": ORANGE,
    "Последовательно": GRAY,
}


def configure_style():
    """Настраивает компактное оформление страницы."""
    st.markdown(
        """
        <style>
        .block-container {
            padding-top: 3.5rem;
            padding-bottom: 2rem;
            max-width: 1600px;
        }

        [data-testid="stMetric"] {
            background-color: #1F2937;
            border: 1px solid #374151;
            border-radius: 10px;
            padding: 14px 16px;
        }

        [data-testid="stMetricLabel"] {
            color: #CBD5E1;
        }

        [data-testid="stMetricValue"] {
            font-size: 1.8rem;
        }

        h1 {
            font-size: 2rem !important;
        }

        h2 {
            font-size: 1.4rem !important;
        }

        h3 {
            font-size: 1.15rem !important;
        }

        [data-testid="stTabs"] {
            margin-top: 0.5rem;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def load_data(db_path):
    """Загружает историю и метрики из SQLite."""
    database = Database(str(db_path))

    return (
        pd.DataFrame(database.get_run_metrics()),
        pd.DataFrame(database.get_job_results()),
        pd.DataFrame(database.get_history()),
        pd.DataFrame(database.get_attempts()),
    )


def short_name(node_id):
    """Возвращает короткое имя теста."""
    return node_id.split("::")[-1]


def show_chart(
    figure,
    height=300,
    zero_y=False,
    integer_x=False,
):
    """Применяет общие настройки оформления графиков."""

    figure.update_layout(
        height=height,
        margin=dict(l=15, r=15, t=50, b=15),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(size=12),
        title=dict(font=dict(size=15)),
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="left",
            x=0,
        ),
    )

    figure.update_xaxes(
        gridcolor="rgba(148,163,184,0.12)"
    )

    figure.update_yaxes(
        gridcolor="rgba(148,163,184,0.12)"
    )

    # Нулевая граница предотвращает преувеличение колебаний.
    if zero_y:
        figure.update_yaxes(rangemode="tozero")

    if integer_x:
        figure.update_xaxes(dtick=1)

    st.plotly_chart(
        figure,
        width="stretch",
        config={
            "displaylogo": False,
            "scrollZoom": False,
        },
    )


def render_overview(runs, history, flaky_tests):
    """Отображает основные показатели системы."""
    latest = runs.iloc[-1]

    successful = runs["status"].isin(
        ["SUCCESS", "SUCCESS_WITH_WARNINGS"]
    ).sum()

    success_rate = successful / len(runs) * 100

    st.subheader("Общая статистика")

    col1, col2, col3, col4 = st.columns(4)

    col1.metric("Запусков с метриками", len(runs))
    col2.metric("Уникальных тестов", history["node_id"].nunique())
    col3.metric("Известных flaky", len(flaky_tests))
    col4.metric("Успешность CI", f"{success_rate:.1f}%")

    st.subheader(f"Последний запуск №{latest['run_id']}")

    status = latest["status"]

    # Учитываем различие обычных и карантинных падений.
    if status == "SUCCESS":
        st.success("Все тесты успешно выполнены.")
    elif status == "SUCCESS_WITH_WARNINGS":
        st.warning(
            "CI успешно завершён. Есть падения flaky-тестов."
        )
    else:
        st.error("Обнаружены блокирующие падения тестов.")

    col1, col2, col3, col4 = st.columns(4)

    col1.metric("Всего тестов", int(latest["total_tests"]))
    col2.metric("Успешных", int(latest["passed"]))
    col3.metric(
        "Блокирующих падений",
        int(latest["blocking_failures"]),
    )
    col4.metric(
        "Падений flaky",
        int(latest["flaky_failures"]),
    )

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "Прогноз ускорения",
        f"{latest['estimated_speedup']:.2f}x",
    )

    col2.metric(
        "Прогноз преимущества LPT",
        f"{latest['lpt_improvement']:.2f}%",
    )

    col3.metric(
        "Макс. время группы",
        f"{latest['parallel_duration']:.2f} сек.",
    )

    col4.metric(
        "Диагностических повторов",
        int(latest["retry_count"]),
    )

    left, right = st.columns(2)

    with left:
        results = pd.DataFrame({
            "Результат": ["Успешно", "Ошибка", "Пропущен"],
            "Количество": [
                latest["passed"],
                latest["failed"],
                latest["skipped"],
            ],
        })

        # Не отображаем категории с нулевыми значениями.
        results = results[results["Количество"] > 0]

        figure = px.pie(
            results,
            names="Результат",
            values="Количество",
            hole=0.65,
            title="Результаты последнего запуска",
            color="Результат",
            color_discrete_map=COLORS,
        )

        figure.add_annotation(
            text=f"<b>{int(latest['total_tests'])}</b><br>тестов",
            x=0.5,
            y=0.5,
            showarrow=False,
            font=dict(size=17),
        )

        show_chart(figure, height=290)

    with right:
        statuses = (
            runs["status"]
            .map(STATUS_NAMES)
            .value_counts()
            .rename_axis("Статус")
            .reset_index(name="Количество")
        )

        figure = px.pie(
            statuses,
            names="Статус",
            values="Количество",
            hole=0.65,
            title="Статусы всех запусков",
            color="Статус",
            color_discrete_map=COLORS,
        )

        figure.add_annotation(
            text=f"<b>{success_rate:.0f}%</b><br>успешность",
            x=0.5,
            y=0.5,
            showarrow=False,
            font=dict(size=17),
        )

        show_chart(figure, height=290)


def render_history(runs):
    """Отображает динамику показателей между запусками."""
    st.subheader("Динамика выполнения тестов")

    # Основной график сохраняем на всю ширину страницы.
    figure = go.Figure()

    duration_columns = [
        ("lpt_duration", "Прогноз LPT", BLUE, "dash"),
        (
            "round_robin_duration",
            "Прогноз Round Robin",
            ORANGE,
            "dash",
        ),
        (
            "parallel_duration",
            "Макс. время группы",
            GREEN,
            "solid",
        ),
        (
            "run_duration",
            "Время оркестрации",
            PURPLE,
            "solid",
        ),
    ]

    for column, label, color, dash in duration_columns:
        figure.add_trace(go.Scatter(
            x=runs["run_id"],
            y=runs[column],
            mode="lines+markers",
            name=label,
            line=dict(
                color=color,
                dash=dash,
                width=2.5,
            ),
        ))

    figure.update_layout(
        xaxis_title="Номер запуска",
        yaxis_title="Время, сек.",
        hovermode="x unified",
    )

    show_chart(
        figure,
        height=340,
        zero_y=True,
        integer_x=True,
    )

    st.caption(
        "Пунктирные линии — прогнозы алгоритмов. "
        "Сплошные линии — измеренные значения."
    )

    # Второстепенные графики размещаем попарно.
    left, right = st.columns(2)

    with left:
        figure = px.line(
            runs,
            x="run_id",
            y="estimated_speedup",
            markers=True,
            title="Прогнозируемое ускорение",
            color_discrete_sequence=[BLUE],
            labels={
                "run_id": "Запуск",
                "estimated_speedup": "Ускорение, раз",
            },
        )

        show_chart(
            figure,
            height=270,
            zero_y=True,
            integer_x=True,
        )

    with right:
        figure = px.line(
            runs,
            x="run_id",
            y="lpt_improvement",
            markers=True,
            title="Прогноз преимущества LPT",
            color_discrete_sequence=[BLUE],
            labels={
                "run_id": "Запуск",
                "lpt_improvement": "Преимущество, %",
            },
        )

        show_chart(
            figure,
            height=270,
            zero_y=True,
            integer_x=True,
        )

    left, right = st.columns(2)

    with left:
        figure = go.Figure()

        # Показываем результаты каждого отдельного запуска.
        for column, label in [
            ("passed", "Успешно"),
            ("failed", "Ошибка"),
            ("skipped", "Пропущен"),
        ]:
            figure.add_trace(go.Bar(
                x=runs["run_id"],
                y=runs[column],
                name=label,
                marker_color=COLORS[label],
            ))

        figure.update_layout(
            title="Результаты тестирования",
            barmode="stack",
            xaxis_title="Запуск",
            yaxis_title="Количество тестов",
        )

        show_chart(
            figure,
            height=290,
            zero_y=True,
            integer_x=True,
        )

    with right:
        figure = go.Figure()

        figure.add_trace(go.Scatter(
            x=runs["run_id"],
            y=runs["known_flaky_count"],
            mode="lines+markers",
            name="Известные до запуска",
            line=dict(color=ORANGE, width=2.5),
        ))

        figure.add_trace(go.Bar(
            x=runs["run_id"],
            y=runs["new_flaky_count"],
            name="Новые flaky",
            marker_color=BLUE,
        ))

        figure.update_layout(
            title="Обнаружение flaky-тестов",
            xaxis_title="Запуск",
            yaxis_title="Количество тестов",
        )

        show_chart(
            figure,
            height=290,
            zero_y=True,
            integer_x=True,
        )

    # Объединяем количество и длительность повторов.
    left, right = st.columns(2)

    with left:
        figure = px.bar(
            runs,
            x="run_id",
            y="retry_count",
            title="Диагностические повторы",
            color_discrete_sequence=[ORANGE],
            text_auto=True,
            labels={
                "run_id": "Запуск",
                "retry_count": "Количество",
            },
        )

        show_chart(
            figure,
            height=260,
            zero_y=True,
            integer_x=True,
        )

    with right:
        figure = px.bar(
            runs,
            x="run_id",
            y="retry_duration",
            title="Длительность повторов",
            color_discrete_sequence=[ORANGE],
            text_auto=".2f",
            labels={
                "run_id": "Запуск",
                "retry_duration": "Время, сек.",
            },
        )

        show_chart(
            figure,
            height=260,
            zero_y=True,
            integer_x=True,
        )

    st.subheader("Таблица запусков")

    table = runs[[
        "run_id",
        "started_at",
        "status",
        "total_tests",
        "passed",
        "failed",
        "known_flaky_count",
        "new_flaky_count",
        "retry_count",
        "parallel_duration",
        "run_duration",
    ]].copy()

    # Приводим дату к удобному для чтения формату UTC.
    table["started_at"] = pd.to_datetime(
        table["started_at"],
        utc=True,
        errors="coerce",
    ).dt.strftime("%d.%m.%Y %H:%M:%S")

    table["status"] = table["status"].map(STATUS_NAMES)

    table = table.rename(columns={
        "run_id": "Запуск",
        "started_at": "Дата и время (UTC)",
        "status": "Статус",
        "total_tests": "Всего",
        "passed": "Успешных",
        "failed": "Ошибок",
        "known_flaky_count": "Известных flaky",
        "new_flaky_count": "Новых flaky",
        "retry_count": "Повторов",
        "parallel_duration": "Макс. время группы, сек.",
        "run_duration": "Оркестрация, сек.",
    })

    st.dataframe(
        table.round(3),
        width="stretch",
        hide_index=True,
    )

    # Экспортируем исходные метрики для внешнего анализа.
    st.download_button(
        "Скачать метрики запусков (CSV)",
        data=runs.to_csv(index=False).encode("utf-8-sig"),
        file_name="run_metrics.csv",
        mime="text/csv",
    )


def render_distribution(runs, jobs, history):
    """Отображает эффективность распределения тестов."""
    st.subheader("Анализ распределения")

    run_id = st.selectbox(
        "Выберите запуск",
        options=runs["run_id"].tolist(),
        index=len(runs) - 1,
        format_func=lambda value: f"Запуск №{value}",
        key="distribution_run",
    )

    selected_run = runs[
        runs["run_id"] == run_id
    ].iloc[0]

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "Прогноз LPT",
        f"{selected_run['lpt_duration']:.3f} сек.",
    )

    col2.metric(
        "Прогноз Round Robin",
        f"{selected_run['round_robin_duration']:.3f} сек.",
    )

    col3.metric(
        "Прогноз преимущества LPT",
        f"{selected_run['lpt_improvement']:.2f}%",
    )

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "Прогноз ускорения",
        f"{selected_run['estimated_speedup']:.2f}x",
    )

    col2.metric(
        "Дисбаланс LPT",
        f"{selected_run['lpt_imbalance']:.2f}%",
    )

    col3.metric(
        "Дисбаланс Round Robin",
        f"{selected_run['round_robin_imbalance']:.2f}%",
    )

    comparison = pd.DataFrame({
        "Алгоритм": [
            "Последовательно",
            "Round Robin",
            "LPT",
        ],
        "Время": [
            selected_run["sequential_duration"],
            selected_run["round_robin_duration"],
            selected_run["lpt_duration"],
        ],
    })

    if jobs.empty:
        selected_jobs = pd.DataFrame()
    else:
        selected_jobs = jobs[
            jobs["run_id"] == run_id
        ].copy()

    left, right = st.columns(2)

    with left:
        figure = px.bar(
            comparison,
            x="Алгоритм",
            y="Время",
            color="Алгоритм",
            color_discrete_map=COLORS,
            text_auto=".2f",
            title="Сравнение прогнозов",
            labels={"Время": "Время, сек."},
        )

        figure.update_layout(showlegend=False)

        show_chart(
            figure,
            height=320,
            zero_y=True,
        )

    with right:
        if selected_jobs.empty:
            st.info("Метрики групп отсутствуют.")
        else:
            # Выделяем карантинную группу в подписях.
            selected_jobs["Группа"] = selected_jobs.apply(
                lambda row: (
                    f"Job {row['job_number']} (flaky)"
                    if row["job_type"] == "flaky"
                    else f"Job {row['job_number']}"
                ),
                axis=1,
            )

            figure = go.Figure()

            figure.add_trace(go.Bar(
                x=selected_jobs["Группа"],
                y=selected_jobs["estimated_duration"],
                name="Прогноз",
                marker_color=BLUE,
            ))

            figure.add_trace(go.Bar(
                x=selected_jobs["Группа"],
                y=selected_jobs["duration"],
                name="Фактическое время",
                marker_color=GREEN,
            ))

            figure.update_layout(
                title="Прогноз и фактическая нагрузка",
                barmode="group",
                yaxis_title="Время, сек.",
            )

            show_chart(
                figure,
                height=320,
                zero_y=True,
            )

    st.caption(
        "Последовательное выполнение и Round Robin — "
        "расчётные базовые варианты. "
        "Фактическое время групп получено при выполнении LPT "
        "и включает накладные расходы запуска тестов."
    )

    if selected_jobs.empty:
        return

    st.subheader("Статистика групп")

    # Используем компактную таблицу вместо отдельного графика.
    group_table = selected_jobs[[
        "Группа",
        "test_count",
        "estimated_duration",
        "duration",
    ]].copy()

    group_table["Отклонение, сек."] = (
        group_table["duration"]
        - group_table["estimated_duration"]
    )

    group_table = group_table.rename(columns={
        "test_count": "Количество тестов",
        "estimated_duration": "Прогноз, сек.",
        "duration": "Фактическое время, сек.",
    })

    st.dataframe(
        group_table.round(3),
        width="stretch",
        hide_index=True,
    )

    st.subheader("Состав групп")

    selected_tests = history[
        history["run_id"] == run_id
    ]

    # Детальный состав доступен по раскрытию группы.
    for _, job in selected_jobs.iterrows():
        job_tests = selected_tests[
            selected_tests["job_number"] == job["job_number"]
        ]

        with st.expander(
            f"{job['Группа']} — {int(job['test_count'])} тестов"
        ):
            table = job_tests[[
                "node_id",
                "status",
                "duration",
            ]].copy()

            table["status"] = table["status"].map(
                RESULT_NAMES
            )

            table = table.rename(columns={
                "node_id": "Идентификатор теста",
                "status": "Результат",
                "duration": "Длительность, сек.",
            })

            st.dataframe(
                table.round(3),
                width="stretch",
                hide_index=True,
            )


def render_flaky(history, attempts, flaky_tests):
    """Отображает статистику нестабильных тестов."""
    st.subheader("Мониторинг flaky-тестов")

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "Известных flaky",
        len(flaky_tests),
    )

    col2.metric(
        "Всего диагностических повторов",
        len(attempts),
    )

    retry_duration = (
        attempts["duration"].sum()
        if not attempts.empty
        else 0.0
    )

    col3.metric(
        "Длительность повторов",
        f"{retry_duration:.2f} сек.",
    )

    st.caption(
        "Классификация рассчитывается по последним "
        "10 основным результатам каждого теста. "
        "Диагностические повторы учитываются отдельно."
    )

    if not flaky_tests:
        st.info("Нестабильные тесты не обнаружены.")
        return

    reason_names = {
        "history": "История",
        "retry": "Диагностический повтор",
    }

    rows = []

    for node_id, information in flaky_tests.items():
        rows.append({
            "Тест": short_name(node_id),
            "Успешных": information["passed"],
            "Падений": information["failed"],
            "Доля падений, %": information["failure_rate"] * 100,
            "Метод обнаружения": ", ".join(
                reason_names.get(reason, reason)
                for reason in information["reasons"]
            ),
        })

    flaky_table = pd.DataFrame(rows)

    # Наиболее нестабильные тесты показываем первыми.
    flaky_table = flaky_table.sort_values(
        "Доля падений, %",
        ascending=False,
    )

    st.subheader("Обнаруженные нестабильные тесты")

    # Встраиваем индикаторы доли падений прямо в таблицу.
    st.dataframe(
        flaky_table.round(2),
        width="stretch",
        hide_index=True,
        column_config={
            "Доля падений, %": st.column_config.ProgressColumn(
                "Доля падений, %",
                min_value=0,
                max_value=100,
                format="%.1f%%",
            ),
        },
    )

    st.subheader("История выполнения flaky-тестов")

    flaky_history = history[
        history["node_id"].isin(flaky_tests)
    ].copy()

    # Кодируем результаты для построения тепловой карты.
    flaky_history["value"] = flaky_history["status"].map({
        "failed": 0,
        "skipped": 1,
        "passed": 2,
    })

    matrix = flaky_history.pivot(
        index="node_id",
        columns="run_id",
        values="value",
    )

    status_matrix = flaky_history.pivot(
        index="node_id",
        columns="run_id",
        values="status",
    )

    status_matrix = status_matrix.reindex(
        index=matrix.index,
        columns=matrix.columns,
    )

    status_text = status_matrix.replace(
        RESULT_NAMES
    ).fillna("Нет результата")

    figure = go.Figure(go.Heatmap(
        z=matrix.values,
        x=[str(value) for value in matrix.columns],
        y=matrix.index.tolist(),
        customdata=status_text.values,
        zmin=0,
        zmax=2,
        colorscale=[
            [0.0, RED],
            [0.2499, RED],
            [0.25, GRAY],
            [0.7499, GRAY],
            [0.75, GREEN],
            [1.0, GREEN],
        ],
        colorbar={
            "tickvals": [0, 1, 2],
            "ticktext": [
                "Ошибка",
                "Пропущен",
                "Успешно",
            ],
        },
        hovertemplate=(
            "Тест: %{y}<br>"
            "Запуск: %{x}<br>"
            "Результат: %{customdata}"
            "<extra></extra>"
        ),
        xgap=3,
        ygap=3,
    ))

    # Сохраняем уникальные идентификаторы на оси графика.
    figure.update_yaxes(
        tickmode="array",
        tickvals=matrix.index.tolist(),
        ticktext=[
            short_name(node_id)
            for node_id in matrix.index
        ],
        autorange="reversed",
    )

    figure.update_xaxes(type="category")

    figure.update_layout(
        xaxis_title="Номер запуска",
        yaxis_title="Тест",
    )

    show_chart(
        figure,
        height=min(650, max(260, len(matrix) * 42 + 100)),
    )

    st.caption(
        "Зелёный — успешное выполнение, "
        "красный — падение, серый — пропуск. "
        "Пустая ячейка означает отсутствие результата."
    )

    # Детальные данные скрываем до запроса пользователя.
    with st.expander("Подробная информация о тесте"):
        render_flaky_details(
            history,
            attempts,
            flaky_tests,
        )


def render_flaky_details(history, attempts, flaky_tests):
    """Отображает историю выбранного нестабильного теста."""
    node_id = st.selectbox(
        "Выберите flaky-тест",
        options=sorted(flaky_tests),
        format_func=short_name,
        key="flaky_test",
    )

    st.code(node_id, language=None)

    test_history = history[
        history["node_id"] == node_id
    ].copy()

    test_history = test_history.sort_values("run_id")

    left, right = st.columns(2)

    with left:
        figure = px.line(
            test_history,
            x="run_id",
            y="duration",
            markers=True,
            title="Динамика длительности теста",
            color_discrete_sequence=[BLUE],
            labels={
                "run_id": "Запуск",
                "duration": "Длительность, сек.",
            },
        )

        show_chart(
            figure,
            height=270,
            zero_y=True,
            integer_x=True,
        )

    with right:
        st.markdown("**Основные результаты**")

        table = test_history[[
            "run_id",
            "status",
            "duration",
            "job_number",
        ]].copy()

        table["status"] = table["status"].map(
            RESULT_NAMES
        )

        st.dataframe(
            table.rename(columns={
                "run_id": "Запуск",
                "status": "Результат",
                "duration": "Время, сек.",
                "job_number": "Группа",
            }).round(3),
            width="stretch",
            hide_index=True,
        )

    st.markdown("**Диагностические попытки**")

    if attempts.empty:
        st.info("Дополнительные попытки отсутствуют.")
        return

    test_attempts = attempts[
        attempts["node_id"] == node_id
    ].copy()

    if test_attempts.empty:
        st.info(
            "Для этого теста дополнительные "
            "попытки отсутствуют."
        )
        return

    # Основной результат не заменяется результатом повтора.
    test_attempts["status"] = test_attempts["status"].map(
        RESULT_NAMES
    )

    test_attempts["original_status"] = (
        test_attempts["original_status"].map(RESULT_NAMES)
    )

    st.dataframe(
        test_attempts[[
            "run_id",
            "original_status",
            "attempt_number",
            "status",
            "duration",
        ]].rename(columns={
            "run_id": "Запуск",
            "original_status": "Основной результат",
            "attempt_number": "Номер повтора",
            "status": "Результат повтора",
            "duration": "Длительность, сек.",
        }).round(3),
        width="stretch",
        hide_index=True,
    )


def main():
    """Основная точка входа дашборда."""
    configure_style()

    st.title("Smart Test Orchestrator")

    st.caption(
        "Мониторинг параллельного тестирования "
        "и анализ эффективности CI/CD"
    )

    st.sidebar.header("Настройки")

    # Получаем доступные локальные базы данных.
    data_dir = ROOT_DIR / "data"
    # Синхронизация доступна даже при отсутствии локальных баз.
    if st.sidebar.button("Получить историю из GitHub", width="stretch"):
        try:
            with st.spinner("Загрузка истории из GitHub Actions..."):
                run = sync_history(data_dir)
            st.session_state["database_source"] = "cloud_history_latest.db"
            st.session_state.pop("distribution_run", None)
            st.sidebar.success("История обновлена.")
            st.sidebar.markdown(f"[Запуск GitHub Actions]({run['url']})")
        except Exception as error:
            st.sidebar.error(f"Не удалось обновить историю: {error}")

    databases = sorted(data_dir.glob("*.db"))

    if not databases:
        st.error("В каталоге data отсутствуют базы данных.")
        return

    names = [path.name for path in databases]
    if st.session_state.get("database_source") not in names:
        st.session_state["database_source"] = next(
            (name for name in ("cloud_history_latest.db", "cloud_history.db")
             if name in names),
            names[0],
        )

    selected_name = st.sidebar.selectbox(
        "Источник данных",
        options=names,
        key="database_source",
    )
    db_path = data_dir / selected_name

    # Нажатие кнопки инициирует повторное чтение SQLite.
    st.sidebar.button(
        "Обновить данные",
        width="stretch",
    )

    try:
        runs, jobs, history, attempts = load_data(db_path)
    except Exception as error:
        st.error(f"Ошибка загрузки базы данных: {error}")
        return

    if runs.empty or history.empty:
        st.warning(
            "В выбранной базе отсутствуют расширенные "
            "метрики запусков."
        )
        return

    runs = runs.sort_values("run_id").reset_index(drop=True)

    detector = FlakyDetector()

    # Используем тот же алгоритм классификации, что и в CI.
    flaky_tests = detector.detect(
        history.to_dict("records"),
        attempts.to_dict("records"),
    )

    st.sidebar.divider()
    st.sidebar.subheader("Источник данных")

    execution_modes = {
        "local": "Локальное выполнение",
        "ci": "GitHub Actions",
    }

    if "execution_mode" in runs.columns:
        mode = runs.iloc[-1]["execution_mode"]

        st.sidebar.write(
            execution_modes.get(mode, mode)
        )

    st.sidebar.write(
        f"Запусков в истории: {history['run_id'].nunique()}"
    )

    st.sidebar.write(f"Запусков с метриками: {len(runs)}")

    st.sidebar.write(
        f"Тестов: {history['node_id'].nunique()}"
    )

    st.sidebar.write(f"Результатов: {len(history)}")

    st.sidebar.caption(
        "Данные загружаются из локальной копии SQLite."
    )

    st.sidebar.divider()
    st.sidebar.caption("Smart Test Orchestrator · v1.0")

    overview, run_history, distribution, flaky = st.tabs([
        "Обзор",
        "История запусков",
        "Распределение тестов",
        "Flaky-тесты",
    ])

    with overview:
        render_overview(runs, history, flaky_tests)

    with run_history:
        render_history(runs)

    with distribution:
        render_distribution(runs, jobs, history)

    with flaky:
        render_flaky(history, attempts, flaky_tests)


if __name__ == "__main__":
    main()
