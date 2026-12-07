import { escapeHtml as e, formatNumber as num } from "./format.js";
import { request } from "./api.js";

function assetsView() {
  const rows = S.assets.filter((a) =>
      `${a.name} ${a.ticker || ""}`
        .toLocaleLowerCase("ru")
        .includes(S.search.toLocaleLowerCase("ru")),
    ),
    page = rows.slice(S.page * 12, S.page * 12 + 12);
  return (
    head(
      "Каталог активов",
      "Инструменты для ваших инвестиционных решений.",
      catalogueEditor()
        ? btn(icon("plus") + " Добавить актив", "add-asset", "primary")
        : "",
    ) +
    `<section class="panel"><div class="panel-head"><div><h2>Инструменты</h2><p>${rows.length} в текущей выборке</p></div></div><form id="asset-filters" class="toolbar"><input class="search" name="search" value="${e(S.search)}" placeholder="Название или тикер" aria-label="Поиск инструмента">${select("category", [["", "Все категории"], ...S.categories.map((c) => [c.id, c.name])], S.category)}${select(
      "status",
      [
        ["", "Любой статус"],
        ["ACTIVE", "Активные"],
        ["INACTIVE", "Неактивные"],
      ],
      S.status,
    )}${select(
      "sort",
      [
        ["NAME:ASC", "По названию"],
        ["CURRENT_PRICE:DESC", "Сначала дороже"],
        ["CURRENT_PRICE:ASC", "Сначала дешевле"],
        ["UPDATED_AT:DESC", "Недавно обновлены"],
      ],
      S.sort,
    )}<button class="btn compact" type="submit">Найти</button></form>${
      page.length
        ? table(
            ["Инструмент", "Категория", "Текущая цена", "Валюта", "Статус", ""],
            page.map(
              (a) =>
                `<tr><td>${assetCell(a)}</td><td>${e(a.category.name)}</td><td><b>${money(a.currentPrice)}</b></td><td>${e(a.currency)}</td><td>${badge(a.status === "ACTIVE" ? "Активен" : "Неактивен", a.status === "ACTIVE" ? "" : "gray")}</td><td>${catalogueEditor() ? btn("Изменить цену", "price", "compact", `data-id="${e(a.id)}"`) : investor() ? btn("Купить", "buy-catalog", "compact soft", `data-id="${e(a.id)}" ${a.status !== "ACTIVE" || !a.category.isActive ? "disabled" : ""}`) : ""}</td></tr>`,
            ),
          )
        : empty(
            "Инструменты не найдены",
            "Измените запрос или условия фильтрации.",
          )
    }${pagination(S.page, rows.length, 12, "asset-page")}</section>`
  );
}
const portfolioSelect = () =>
  `<select class="select portfolio-select" name="portfolio-selection" aria-label="Выбор портфеля">${S.portfolios.map((p) => `<option value="${e(p.id)}" ${S.pid === p.id ? "selected" : ""}>${e(p.name)} · ${e(p.baseCurrency)}</option>`).join("")}</select>`;
function reportsView() {
  return (
    head(
      "Отчёты",
      "Сохранённые результаты и аналитика ваших инвестиций.",
      S.portfolios.length
        ? btn(icon("plus") + " Создать отчёт", "report", "primary")
        : "",
    ) +
    `<section class="panel"><div class="panel-head"><h2>Инвестиционные отчёты</h2>${portfolioSelect()}</div>${reportList(S.reports)}</section>`
  );
}
function noticesView() {
  const rows = S.notices.filter((n) => !S.unread || n.status === "UNREAD");
  return (
    head("Уведомления", "Изменения в портфелях и готовые документы.") +
    `<section class="panel"><div class="panel-head"><h2>Ваши события</h2><label class="small muted"><input type="checkbox" name="unread-only" ${S.unread ? "checked" : ""}> Только непрочитанные</label></div>${rows.length ? rows.map((n) => `<div class="notice ${n.status === "UNREAD" ? "unread" : ""}"><span class="notice-icon">${icon(n.objectType === "REPORT" ? "report" : "bell")}</span><div class="notice-text"><p>${e(n.text)}</p><time>${e(when(n.createdAt))}</time></div>${n.status === "UNREAD" ? btn("Прочитано", "mark-read", "compact", `data-id="${e(n.id)}"`) : badge("Прочитано", "gray")}</div>`).join("") : empty("Здесь пока тихо", "Уведомим вас об изменениях стоимости портфеля и готовности отчётов.")}</section>`
  );
}
function usersView() {
  return (
    head("Пользователи", "Управление доступом к инвестиционному кабинету.") +
    `<section class="panel"><div class="panel-head"><h2>Аккаунты системы</h2></div>${
      S.users.length
        ? table(
            ["Пользователь", "Роль", "Статус", ""],
            S.users.map(
              (u) =>
                `<tr><td><b>${e(u.name)}</b><div class="asset-sub">${e(u.id.slice(0, 8))}</div></td><td>${roles[u.role]}</td><td>${badge(u.status === "ACTIVE" ? "Активен" : "Заблокирован", u.status === "ACTIVE" ? "" : "red")}</td><td>${u.id !== S.user.id ? btn(u.status === "ACTIVE" ? "Заблокировать" : "Разблокировать", "user-status", `compact ${u.status === "ACTIVE" ? "danger" : "soft"}`, `data-id="${e(u.id)}"`) : '<span class="muted small">Ваш аккаунт</span>'}</td></tr>`,
            ),
          )
        : empty(
            "Пользователи не найдены",
            "Здесь будут зарегистрированные аккаунты.",
          )
    }</section>`
  );
}
function categoriesView() {
  return (
    head(
      "Категории",
      "Группируйте инструменты и управляйте их доступностью.",
      btn(icon("plus") + " Создать категорию", "category", "primary"),
    ) +
    `<section class="panel"><div class="panel-head"><h2>Категории инструментов</h2></div>${
      S.categories.length
        ? table(
            ["Название", "Описание", "Статус", ""],
            S.categories.map(
              (c) =>
                `<tr><td><b>${e(c.name)}</b></td><td>${e(c.description || "—")}</td><td>${badge(c.isActive ? "Активна" : "Неактивна", c.isActive ? "" : "gray")}</td><td>${btn("Изменить", "category", "compact", `data-id="${e(c.id)}"`)}</td></tr>`,
            ),
          )
        : empty(
            "Добавьте первую категорию",
            "После этого брокеры смогут создавать инструменты в этой категории.",
          )
    }</section>`
  );
}
function draw() {
  if (!S.user) return;
  if (S.error)
    return shell(
      head("Не удалось загрузить данные", "Попробуйте обновить страницу.") +
        `<div class="panel">${empty("Временная ошибка", S.error, btn("Повторить загрузку", "refresh", "primary"))}</div>`,
    );
  const [page] = route();
  const view =
    page === "portfolio"
      ? detailView()
      : page === "assets"
        ? assetsView()
        : page === "reports"
          ? reportsView()
          : page === "notifications"
            ? noticesView()
            : page === "users" && admin()
              ? usersView()
              : page === "categories" && admin()
                ? categoriesView()
                : overview(page);
  shell(view);
}
async function getAssets(
  filter = {},
  sort = { field: "NAME", direction: "ASC" },
) {
  const rows = [];
  let offset = 0;
  while (true) {
    const data = await api("assets", {
      filter,
      sort,
      page: { limit: 100, offset },
    });
    rows.push(...data.assets.nodes);
    if (!data.assets.pageInfo.hasNextPage) break;
    offset += 100;
  }
  return rows;
}
async function refresh(quiet = false) {
  if (!S.user) return;
  clearTimeout(poll);
  const current = ++generation,
    [page, id] = route();
  S.error = "";
  if (!quiet)
    shell(
      head("Ваш инвестиционный кабинет", "Загружаем актуальные данные…") +
        '<div class="panel loading"><span class="spinner"></span>Подключаем ваши портфели</div>',
    );
  try {
    const [categories, notices] = await Promise.all([
      api("categories"),
      api("notifications"),
    ]);
    if (current !== generation) return;
    S.categories = categories.assetCategories;
    S.notices = notices.notifications;
    if (S.user.role !== "BROKER") {
      const data = await api("portfolios");
      if (current !== generation) return;
      S.portfolios = data.myPortfolios;
      S.pid =
        page === "portfolio"
          ? id
          : S.portfolios.some((p) => p.id === S.pid)
            ? S.pid
            : S.portfolios[0]?.id || "";
    }
    if (page === "assets") {
      const [field, direction] = S.sort.split(":");
      const rows = await getAssets(
        {
          ...(S.status ? { status: S.status } : {}),
          ...(S.category ? { categoryId: S.category } : {}),
        },
        { field, direction },
      );
      if (current !== generation) return;
      S.assets = rows;
    }
    if (page === "portfolio" && S.pid) {
      const result = await Promise.allSettled([
        api("detail", { id: S.pid }),
        api("funds", { id: S.pid }),
        api("trades", {
          id: S.pid,
          filter: S.tradeType ? { type: S.tradeType } : {},
          page: { limit: 10, offset: S.tradePage * 10 },
        }),
      ]);
      if (current !== generation) return;
      if (result[0].status === "fulfilled")
        S.detail = result[0].value.portfolio;
      else if (
        ["NOT_FOUND", "FAILED_PRECONDITION"].includes(result[0].reason.code) &&
        S.portfolios.some((p) => p.id === S.pid)
      ) {
        S.detail = null;
        poll = setTimeout(() => refresh(true), 2500);
      } else throw result[0].reason;
      S.funds =
        result[1].status === "fulfilled" ? result[1].value.fundsOperations : [];
      S.trades =
        result[2].status === "fulfilled" ? result[2].value.trades.nodes : [];
      S.tradeTotal =
        result[2].status === "fulfilled"
          ? result[2].value.trades.totalCount
          : 0;
    }
    if (page === "reports")
      S.reports = S.pid
        ? (await api("reports", { id: S.pid })).investmentReports
        : [];
    if (page === "users" && admin()) S.users = (await api("users")).users;
    if (current === generation) draw();
  } catch (error) {
    if (current === generation && S.user) {
      S.error = explain(error);
      draw();
    }
  }
}

function closeModal() {
  modalRoot.innerHTML = "";
  document.body.style.overflow = "";
  focusBeforeModal?.focus?.();
}
function modal(title, subtitle, content, submitText, submit, options = {}) {
  focusBeforeModal = document.activeElement;
  modalRoot.innerHTML = `<div class="modal-backdrop"><section class="modal ${options.wide ? "wide" : ""}" role="dialog" aria-modal="true" aria-labelledby="dialog-title"><header class="modal-head"><h2 id="dialog-title">${e(title)}</h2><button data-action="close-modal" aria-label="Закрыть">×</button></header><div class="modal-body"><p class="modal-sub">${e(subtitle)}</p><form id="dialog-form"><div class="form-error" role="alert"></div>${content}<div class="modal-footer">${btn("Отмена", "close-modal")}<button class="btn primary" type="submit">${e(submitText)}</button></div></form></div></section></div>`;
  document.body.style.overflow = "hidden";
  const form = $("#dialog-form"),
    submitButton = $("button[type=submit]", form);
  let saved = null,
    running = false,
    uncertain = false;
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (running) return;
    running = true;
    submitButton.disabled = true;
    $(".form-error", form).textContent = "";
    try {
      const values = Object.fromEntries(new FormData(form));
      if (!saved) saved = values;
      await submit(saved);
      if (form.isConnected) closeModal();
    } catch (error) {
      const message = explain(error);
      $(".form-error", form).textContent =
        message +
        (error.trace ? ` Код обращения: ${error.trace.slice(0, 12)}.` : "");
      if (error.code === "SERVICE_UNAVAILABLE") {
        uncertain = true;
        for (const control of form.elements)
          if (!["submit", "button"].includes(control.type))
            control.disabled = true;
        if (options.keyed) {
          submitButton.textContent = "Повторить ту же операцию";
          $(".form-error", form).textContent +=
            " Ответ мог потеряться. Повтор с теми же параметрами не спишет средства дважды.";
        } else {
          submitButton.textContent = "Проверьте результат в списке";
          $(".form-error", form).textContent +=
            " Действие могло сохраниться. Закройте окно и обновите список перед повтором.";
        }
      } else if (!uncertain) saved = null;
    } finally {
      running = false;
      submitButton.disabled = uncertain && !options.keyed;
    }
  });
  const first = $("input:not([type=checkbox]),select", form);
  (first || $("button", modalRoot))?.focus();
}
const currencyField = () =>
  field(
    "Базовая валюта",
    input(
      "baseCurrency",
      "USD",
      'required maxlength="3" pattern="[A-Za-z]{3}" list="currencies"',
    ),
  ) +
  '<datalist id="currencies"><option value="USD"><option value="EUR"><option value="BYN"><option value="RUB"></datalist>';
function createPortfolio() {
  modal(
    "Новый портфель",
    "Выберите понятное название и валюту учёта.",
    field(
      "Название",
      input(
        "name",
        "",
        'required maxlength="120" placeholder="Например, Долгосрочные инвестиции"',
      ),
    ) + currencyField(),
    "Создать портфель",
    async (values) => {
      const data = await api("createPortfolio", {
        input: {
          name: values.name.trim(),
          baseCurrency: values.baseCurrency.toUpperCase(),
        },
      });
      toast("Портфель создан");
      S.detail = null;
      S.pid = data.createPortfolio.id;
      S.tab = "trades";
      location.hash = "#portfolio/" + S.pid;
      await refresh();
    },
  );
}
function fundsDialog(type) {
  const p = portfolio();
  if (!p) return;
  const key = crypto.randomUUID();
  modal(
    type === "DEPOSIT" ? "Пополнить портфель" : "Вывести средства",
    p.name,
    `<div class="summary">Валюта операции: <b>${e(p.baseCurrency)}</b>${S.detail ? `<br>Свободные средства: <b>${money(S.detail.analytics.cashBalance, p.baseCurrency)}</b>` : ""}</div>` +
      field(
        "Сумма",
        input("amount", "", 'required inputmode="decimal" placeholder="0,00"'),
        `В ${p.baseCurrency}, не более двух знаков после запятой.`,
      ),
    type === "DEPOSIT" ? "Пополнить" : "Вывести",
    async (values) => {
      const amount = values.amount.trim().replace(",", ".");
      if (!/^\d+(\.\d{1,2})?$/.test(amount) || !/[1-9]/.test(amount))
        throw new Error("Введите положительную сумму с точностью до копейки.");
      await api("fundsOperation", {
        input: {
          portfolioId: p.id,
          type,
          amount,
          currency: p.baseCurrency,
          idempotencyKey: key,
        },
      });
      toast(type === "DEPOSIT" ? "Средства зачислены" : "Вывод выполнен");
      await afterChange();
    },
    { keyed: true },
  );
}
async function tradeDialog(type, assetId = "", forcedPortfolio = "") {
  let p = forcedPortfolio
    ? S.portfolios.find((p) => p.id === forcedPortfolio)
    : portfolio();
  if (!p && S.portfolios.length)
    p = S.portfolios.find((p) => p.status === "ACTIVE");
  if (!p) {
    toast("Сначала создайте портфель.", true);
    return;
  }
  const rows =
    type === "SELL"
      ? (S.detail?.positions || [])
          .filter((r) => Number(r.quantity) > 0)
          .map((r) => ({ ...r.asset, available: r.quantity }))
      : await getAssets({ status: "ACTIVE" });
  const eligible = rows.filter(
    (a) =>
      a.currency === p.baseCurrency &&
      a.status === "ACTIVE" &&
      Number(a.currentPrice) > 0 &&
      (type === "SELL" || a.category.isActive),
  );
  if (!eligible.length) {
    toast("В этом портфеле нет доступных для операции инструментов.", true);
    return;
  }
  const key = crypto.randomUUID();
  modal(
    type === "BUY" ? "Купить актив" : "Продать актив",
    `${p.name} · ${p.baseCurrency}`,
    field(
      "Инструмент",
      select(
        "assetId",
        eligible.map((a) => [
          a.id,
          `${a.ticker || a.name} · ${money(a.currentPrice, p.baseCurrency)}${a.available ? " · доступно " + num(a.available, 0) : ""}`,
        ]),
        assetId || eligible[0].id,
      ),
    ) +
      field(
        "Количество",
        input(
          "quantity",
          "",
          'required inputmode="decimal" placeholder="Например, 2"',
        ),
        "Не более восьми знаков после запятой.",
      ) +
      '<div class="info-note">Сделка будет выполнена по текущей цене инструмента. На покупку используются свободные средства портфеля.</div>',
    type === "BUY" ? "Купить" : "Продать",
    async (values) => {
      const quantity = values.quantity.trim().replace(",", ".");
      if (!/^\d+(\.\d{1,8})?$/.test(quantity) || !/[1-9]/.test(quantity))
        throw new Error(
          "Введите положительное количество, не более восьми знаков после запятой.",
        );
      const operation = type === "BUY" ? "buyAsset" : "sellAsset";
      const result = await api(operation, {
        input: {
          portfolioId: p.id,
          assetId: values.assetId,
          quantity,
          operationId: key,
        },
      });
      toast(
        `${type === "BUY" ? "Покупка" : "Продажа"} выполнена: ${money(result[operation].trade.amount, p.baseCurrency)}`,
      );
      S.pid = p.id;
      if (route()[0] !== "portfolio") location.hash = "#portfolio/" + p.id;
      await afterChange();
    },
    { keyed: true },
  );
}
async function afterChange() {
  await refresh(true);
  let rounds = 0;
  const target = route().join("/");
  const again = async () => {
    if (
      !S.user ||
      route().join("/") !== target ||
      rounds++ >= 5 ||
      modalRoot.children.length
    )
      return;
    await refresh(true);
    poll = setTimeout(again, 2200);
  };
  poll = setTimeout(again, 1200);
}
function reportDialog() {
  if (!S.portfolios.length) {
    toast("Сначала создайте портфель.", true);
    return;
  }
  const now = new Date(),
    today = [
      now.getFullYear(),
      String(now.getMonth() + 1).padStart(2, "0"),
      String(now.getDate()).padStart(2, "0"),
    ].join("-");
  modal(
    "Создать отчёт",
    "Сохраним снимок портфеля и финансовые показатели за выбранный период.",
    field(
      "Портфель",
      select(
        "portfolioId",
        S.portfolios.map((p) => [p.id, `${p.name} · ${p.baseCurrency}`]),
        S.pid,
      ),
    ) +
      `<div class="form-row">${field("Начало периода", input("from", today.slice(0, 4) + "-01-01", 'required type="date"'))}${field("Конец периода", input("to", today, 'required type="date"'))}</div>`,
    "Сформировать отчёт",
    async (values) => {
      if (values.from > values.to)
        throw new Error("Начало периода должно быть раньше его окончания.");
      const result = await api("generateReport", {
        input: {
          portfolioId: values.portfolioId,
          period: { from: values.from, to: values.to },
        },
      });
      S.reports.unshift(result.generateInvestmentReport);
      toast("Отчёт готов и сохранён");
      await afterChange();
    },
  );
}
function viewReport(id) {
  focusBeforeModal = document.activeElement;
  const r = [...S.reports, ...(S.detail?.reports || [])].find(
    (r) => r.id === id,
  );
  if (!r) return;
  const snapshot = r.snapshot,
    analytics = snapshot.analytics || snapshot;
  const currency =
    snapshot.portfolio?.base_currency ||
    snapshot.currency ||
    portfolio()?.baseCurrency ||
    "";
  modalRoot.innerHTML = `<div class="modal-backdrop"><section class="modal wide" role="dialog" aria-modal="true" aria-labelledby="dialog-title"><div class="modal-head"><h2 id="dialog-title">Инвестиционный отчёт</h2><button data-action="close-modal" aria-label="Закрыть">×</button></div><div class="modal-body"><p class="modal-sub">${date(r.period.from)} — ${date(r.period.to)} · Сохранён ${date(r.generatedAt)}</p><div class="report-values"><div><label>Стоимость активов</label><b>${money(analytics.current_value ?? analytics.currentValue, currency)}</b></div><div><label>Финансовый результат</label><b>${money(analytics.financial_result ?? analytics.financialResult, currency)}</b></div><div><label>Свободные средства</label><b>${money(analytics.cash_balance ?? analytics.cashBalance, currency)}</b></div><div><label>Доходность</label><b>${pct(analytics.return_rate ?? analytics.returnRate)}</b></div></div><details><summary class="muted small">Полный сохранённый снимок</summary><pre>${e(JSON.stringify(snapshot, null, 2))}</pre></details><div class="modal-footer">${btn("Закрыть", "close-modal")}${btn(icon("download") + " Скачать отчёт", "download-report", "primary", `data-id="${e(r.id)}"`)}</div></div></section></div>`;
  document.body.style.overflow = "hidden";
  $("button", modalRoot)?.focus();
}
function categoryDialog(id) {
  const c = S.categories.find((c) => c.id === id);
  modal(
    c ? "Изменить категорию" : "Новая категория",
    "Категории помогают группировать инвестиционные инструменты.",
    field(
      "Название",
      input("name", c?.name || "", 'required maxlength="100"'),
    ) +
      field(
        "Описание",
        `<textarea name="description" maxlength="2000">${e(c?.description || "")}</textarea>`,
      ) +
      field(
        "Статус",
        select(
          "isActive",
          [
            ["true", "Активна"],
            ["false", "Неактивна"],
          ],
          String(c?.isActive ?? true),
        ),
      ),
    "Сохранить",
    async (values) => {
      await api("category", {
        input: {
          ...(c ? { id: c.id } : {}),
          name: values.name.trim(),
          description: values.description || null,
          isActive: values.isActive === "true",
        },
      });
      toast("Категория сохранена");
      await refresh(true);
    },
  );
}
function addAsset() {
  const cats = S.categories.filter((c) => c.isActive);
  if (!cats.length) {
    toast("Сначала администратор должен создать активную категорию.", true);
    return;
  }
  modal(
    "Добавить актив",
    "Создайте инструмент в каталоге.",
    field("Название", input("name", "", 'required maxlength="160"')) +
      `<div class="form-row">${field("Тикер", input("ticker", "", 'maxlength="32" placeholder="Например, AAPL"'))}${field(
        "Категория",
        select(
          "categoryId",
          cats.map((c) => [c.id, c.name]),
        ),
      )}</div><div class="form-row">${field("Текущая цена", input("currentPrice", "", 'required inputmode="decimal" placeholder="0,00"'))}${field("Валюта", input("currency", "USD", 'required maxlength="3" pattern="[A-Za-z]{3}"'))}</div>` +
      field(
        "Статус",
        select("status", [
          ["ACTIVE", "Активен"],
          ["INACTIVE", "Неактивен"],
        ]),
      ),
    "Добавить",
    async (values) => {
      await api("addAsset", {
        input: {
          ...values,
          ticker: values.ticker || null,
          currentPrice: values.currentPrice.replace(",", "."),
          currency: values.currency.toUpperCase(),
        },
      });
      toast("Инструмент добавлен");
      await refresh(true);
    },
  );
}
function priceDialog(id) {
  const a = S.assets.find((a) => a.id === id);
  if (!a) return;
  modal(
    "Изменить цену",
    `${a.name} · ${a.ticker || a.currency}`,
    field(
      `Новая цена, ${a.currency}`,
      input("newPrice", a.currentPrice, 'required inputmode="decimal"'),
    ) +
      '<div class="info-note">После изменения цены оценки портфелей и уведомления обновятся автоматически.</div>',
    "Сохранить цену",
    async (values) => {
      await api("price", {
        input: { assetId: a.id, newPrice: values.newPrice.replace(",", ".") },
      });
      toast("Цена обновлена");
      await refresh(true);
    },
  );
}
function statusDialog(id) {
  const u = S.users.find((u) => u.id === id);
  if (!u) return;
  const blocked = u.status === "ACTIVE";
  modal(
    blocked ? "Заблокировать пользователя" : "Восстановить доступ",
    u.name,
    `<div class="info-note">${blocked ? "Все активные сеансы будут завершены. Для восстановления доступа администратор должен разблокировать пользователя." : "Пользователь сможет войти заново. Ранее отозванные сеансы останутся недействительными."}</div>`,
    blocked ? "Заблокировать" : "Разблокировать",
    async () => {
      await api("setStatus", {
        input: { userId: u.id, status: blocked ? "BLOCKED" : "ACTIVE" },
      });
      toast("Статус пользователя изменён");
      await refresh(true);
    },
  );
}

async function action(event) {
  const target = event.target.closest("[data-action]");
  if (!target || target.disabled) return;
  const name = target.dataset.action,
    id = target.dataset.id;
  try {
    if (name === "auth-login") auth();
    else if (name === "auth-register") auth(true);
    else if (name === "demo") {
      const form = $("#auth-form");
      form.elements.contact.value = target.dataset.role + "@demo.local";
      form.elements.password.value = "demo-password";
      form.elements.contact.focus();
    } else if (name === "logout") logout();
    else if (name === "refresh") await refresh(true);
    else if (name === "create-portfolio") createPortfolio();
    else if (name === "close-modal") closeModal();
    else if (name === "deposit") fundsDialog("DEPOSIT");
    else if (name === "withdraw") fundsDialog("WITHDRAW");
    else if (name === "buy") await tradeDialog("BUY");
    else if (name === "sell") await tradeDialog("SELL", id);
    else if (name === "buy-catalog") {
      const a = S.assets.find((a) => a.id === id),
        portfolios = S.portfolios.filter(
          (p) => p.status === "ACTIVE" && p.baseCurrency === a?.currency,
        );
      if (!portfolios.length) {
        toast(
          `Создайте активный портфель в валюте ${a?.currency || "актива"}.`,
          true,
        );
        return;
      }
      if (portfolios.length === 1)
        await tradeDialog("BUY", id, portfolios[0].id);
      else
        modal(
          "Выберите портфель",
          `Покупка ${a.name}`,
          field(
            "Портфель",
            select(
              "portfolioId",
              portfolios.map((p) => [p.id, p.name]),
            ),
          ),
          "Продолжить",
          async (values) => {
            const chosen = values.portfolioId;
            setTimeout(
              () =>
                tradeDialog("BUY", id, chosen).catch((error) =>
                  toast(explain(error), true),
                ),
              0,
            );
          },
        );
    } else if (name === "tab") {
      S.tab = id;
      draw();
    } else if (name === "asset-page") {
      S.page = Number(target.dataset.page);
      draw();
    } else if (name === "trade-page") {
      S.tradePage = Number(target.dataset.page);
      await refresh(true);
    } else if (name === "report") reportDialog();
    else if (name === "open-report") viewReport(id);
    else if (name === "mark-read") {
      target.disabled = true;
      await api("markRead", { id });
      S.notices = S.notices.map((n) =>
        n.id === id ? { ...n, status: "READ" } : n,
      );
      draw();
    } else if (name === "category") categoryDialog(id);
    else if (name === "add-asset") addAsset();
    else if (name === "price") priceDialog(id);
    else if (name === "user-status") statusDialog(id);
    else if (name === "download-report") {
      const r = [...S.reports, ...(S.detail?.reports || [])].find(
        (r) => r.id === id,
      );
      if (r) {
        const url = URL.createObjectURL(
            new Blob([JSON.stringify(r, null, 2)], {
              type: "application/json",
            }),
          ),
          link = document.createElement("a");
        link.href = url;
        link.download = "investment-report-" + r.id + ".json";
        link.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
      }
    }
  } catch (error) {
    toast(explain(error), true);
    target.disabled = false;
  }
}
document.addEventListener("click", action);
document.addEventListener("submit", (event) => {
  if (event.target.id === "asset-filters") {
    event.preventDefault();
    const values = Object.fromEntries(new FormData(event.target));
    S.search = values.search.trim();
    S.category = values.category;
    S.status = values.status;
    S.sort = values.sort;
    S.page = 0;
    refresh(true);
  }
});
document.addEventListener("change", (event) => {
  if (event.target.name === "portfolio-selection") {
    S.pid = event.target.value;
    refresh(true);
  }
  if (event.target.name === "unread-only") {
    S.unread = event.target.checked;
    draw();
  }
  if (event.target.name === "trade-type") {
    S.tradeType = event.target.value;
    S.tradePage = 0;
    refresh(true);
  }
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") closeModal();
  if (event.key === "Tab" && modalRoot.children.length) {
    const nodes = [
      ...modalRoot.querySelectorAll(
        "button:not(:disabled),input:not(:disabled),select:not(:disabled),textarea:not(:disabled),summary",
      ),
    ];
    if (!nodes.length) return;
    const first = nodes[0],
      last = nodes[nodes.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  }
});
window.addEventListener("hashchange", () => {
  if (S.user) {
    S.detail = null;
    S.tab = "trades";
    S.tradePage = 0;
    refresh();
  }
});
async function initialize() {
  if (!S.token) {
    auth();
    return;
  }
  try {
    S.user = (await api("me")).me;
    await refresh();
  } catch (error) {
    if (error.code === "UNAUTHENTICATED") logout();
    else {
      auth();
      toast(explain(error), true);
    }
  }
}
queueMicrotask(initialize);

const $ = (s, r = document) => r.querySelector(s),
  app = $("#app"),
  modalRoot = $("#modal-root");
const S = {
  token: sessionStorage.getItem("capital.session") || "",
  user: null,
  portfolios: [],
  assets: [],
  categories: [],
  notices: [],
  users: [],
  detail: null,
  funds: [],
  trades: [],
  tradeTotal: 0,
  reports: [],
  pid: "",
  tab: "positions",
  page: 0,
  search: "",
  status: "ACTIVE",
  category: "",
  sort: "NAME:ASC",
  tradePage: 0,
  tradeType: "",
  unread: false,
  error: "",
};
let generation = 0,
  poll = null,
  focusBeforeModal = null;
const roles = {
    INVESTOR: "Инвестор",
    BROKER: "Брокер",
    ADMIN: "Администратор",
  },
  colors = ["#5d7ce8", "#28a69a", "#e5b060", "#9b8bd3", "#79afcb", "#e28893"];
const paths = {
  grid: '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
  wallet:
    '<path d="M20 8V4H6a3 3 0 0 0-3 3v13h17V8H6a2 2 0 0 1 0-4m14 8h-5v4h5"/>',
  chart: '<path d="M4 19V4m0 15h16M8 14l4-5 4 3 4-7"/>',
  assets: '<path d="M4 9h16M4 20h16M6 9v11m6-11v11m6-11v11M3 9l9-6 9 6"/>',
  report: '<path d="M14 3H5v18h14V8zM14 3v5h5M8 12h8m-8 4h5"/>',
  bell: '<path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4"/>',
  users:
    '<circle cx="9" cy="8" r="3"/><path d="M3 20v-3a6 6 0 0 1 12 0v3m1-14a3 3 0 0 1 0 6m2 3a5 5 0 0 1 3 5"/>',
  category: '<path d="M3 3h7l11 11-7 7L3 10z"/><circle cx="7" cy="7" r="1"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  arrow: '<path d="M5 12h14m-5-5 5 5-5 5"/>',
  refresh:
    '<path d="M20 7v5h-5M4 17v-5h5M6 6a8 8 0 0 1 13 3M5 15a8 8 0 0 0 13 3"/>',
  logout: '<path d="M9 4H4v16h5m6-13 5 5-5 5m-8-5h13"/>',
  up: '<path d="m6 14 6-6 6 6M12 8v12"/>',
  download: '<path d="M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5"/>',
};
const icon = (name) =>
  `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true">${paths[name] || paths.wallet}</svg>`;
const btn = (text, action, kind = "", extra = "") =>
  `<button type="button" class="btn ${kind}" data-action="${action}" ${extra}>${text}</button>`;
const badge = (text, kind = "") =>
  `<span class="pill ${kind}"><span class="dot"></span>${e(text)}</span>`;
const investor = () => S.user?.role === "INVESTOR",
  admin = () => S.user?.role === "ADMIN",
  catalogueEditor = () => ["BROKER", "ADMIN"].includes(S.user?.role);
const route = () =>
  (
    location.hash.slice(1) ||
    (S.user?.role === "BROKER" ? "assets" : "overview")
  ).split("/");
const portfolio = () =>
  S.detail?.portfolio || S.portfolios.find((p) => p.id === S.pid);
const money = (value, currency = "") =>
  num(value) + (currency ? " " + e(currency) : "");
const pct = (value) =>
  value == null
    ? "—"
    : `${Number(value) > 0 ? "+" : ""}${(Number(value) * 100).toLocaleString("ru-RU", { maximumFractionDigits: 2 })}%`;
const tone = (value) => (Number(value) < 0 ? "negative" : "positive");
const date = (value) =>
  value
    ? new Date(value).toLocaleDateString("ru-RU", {
        day: "2-digit",
        month: "short",
        year: "numeric",
      })
    : "—";
const when = (value) =>
  value
    ? new Date(value).toLocaleString("ru-RU", {
        day: "2-digit",
        month: "short",
        hour: "2-digit",
        minute: "2-digit",
      })
    : "—";
const input = (name, value = "", attrs = "") =>
  `<input name="${name}" value="${e(value)}" ${attrs}>`;
const select = (name, options, value = "") =>
  `<select name="${name}">${options.map(([id, text]) => `<option value="${e(id)}" ${String(id) === String(value) ? "selected" : ""}>${e(text)}</option>`).join("")}</select>`;
const field = (label, control, help = "") => {
  const name = control.match(/name="([^"]+)"/)?.[1] || "value";
  const id = "field-" + name;
  const linked = control.replace(
    /<(input|select|textarea)\b/,
    `<$1 id="${e(id)}"`,
  );
  return `<div class="field"><label for="${e(id)}">${e(label)}</label>${linked}${help ? `<small>${e(help)}</small>` : ""}</div>`;
};
const empty = (title, text, action = "") =>
  `<div class="empty">${icon("wallet")}<h3>${e(title)}</h3><p>${e(text)}</p>${action}</div>`;
const table = (heads, rows) =>
  `<div class="table-wrap"><table><thead><tr>${heads.map((h) => `<th>${h}</th>`).join("")}</tr></thead><tbody>${rows.join("")}</tbody></table></div>`;
const assetCell = (a) =>
  `<div class="asset-cell"><span class="asset-symbol">${e((a.ticker || a.name).slice(0, 3).toUpperCase())}</span><div><div class="asset-name">${e(a.name)}</div><div class="asset-sub">${e(a.ticker || a.currency)}</div></div></div>`;
function explain(error) {
  return (
    {
      UNAUTHENTICATED: "Сеанс завершён. Войдите в аккаунт ещё раз.",
      FORBIDDEN: "У вас нет доступа к этому действию.",
      FAILED_PRECONDITION:
        "Данные ещё обновляются. Подождите несколько секунд и повторите действие.",
      SERVICE_UNAVAILABLE:
        "Сервис временно недоступен. Попробуйте ещё раз немного позже.",
      CONFLICT: "Операция уже существует или её параметры изменились.",
      INTERNAL_ERROR: "Не удалось выполнить действие. Попробуйте позже.",
    }[error.code] ||
    error.message ||
    "Не удалось выполнить действие."
  );
}
function toast(text, error = false) {
  const node = document.createElement("div");
  node.className = "toast" + (error ? " error" : "");
  node.textContent = text;
  $("#toasts").append(node);
  setTimeout(() => node.remove(), 6500);
}
async function api(name, variables = {}) {
  try {
    return await request(name, variables, S.token);
  } catch (error) {
    if (error.code === "UNAUTHENTICATED" && S.user) {
      logout();
      toast(explain(error), true);
    }
    throw error;
  }
}
function logout() {
  clearTimeout(poll);
  generation++;
  S.token = "";
  S.user = null;
  S.detail = null;
  S.pid = "";
  S.portfolios = [];
  S.reports = [];
  S.users = [];
  S.notices = [];
  S.funds = [];
  S.trades = [];
  sessionStorage.removeItem("capital.session");
  closeModal();
  auth();
}
function auth(register = false) {
  app.innerHTML = `<div class="auth"><section class="auth-story"><a href="/" class="brand"><span class="brand-mark">К</span>Капитал</a><div class="auth-copy"><div class="eyebrow">Личный инвестиционный кабинет</div><h1>Ваши инвестиции.<br><span>Всё под контролем.</span></h1><p>Следите за активами, управляйте портфелями и принимайте решения на основе ваших данных.</p><div class="auth-features"><span>Все активы в одном месте</span><span>Понятная аналитика</span></div></div><div class="auth-footer">Система управления инвестиционным портфелем · Учебный проект</div></section><section class="auth-panel"><div class="auth-form"><h2>${register ? "Создать аккаунт" : "С возвращением"}</h2><p class="muted">${register ? "Начните управлять своим инвестиционным портфелем." : "Войдите, чтобы открыть ваши портфели."}</p><div class="auth-tabs"><button class="${register ? "" : "active"}" data-action="auth-login">Вход</button><button class="${register ? "active" : ""}" data-action="auth-register">Регистрация</button></div><form id="auth-form" data-mode="${register ? "register" : "login"}"><div class="form-error" role="alert"></div>${register ? field("Ваше имя", input("name", "", 'required maxlength="120" autocomplete="name" placeholder="Как к вам обращаться"')) : ""}${field("Электронная почта или контакт", input("contact", "", 'required maxlength="160" autocomplete="username" placeholder="name@example.com"'))}${field("Пароль", input("password", "", `type="password" required minlength="${register ? "8" : "1"}" maxlength="128" autocomplete="${register ? "new-password" : "current-password"}" placeholder="Введите пароль"`))}${
    register
      ? field(
          "Тип аккаунта",
          select("role", [
            ["INVESTOR", "Инвестор — управление портфелями"],
            ["BROKER", "Брокер — каталог и цены"],
          ]),
        )
      : ""
  }<button class="btn primary" type="submit">${register ? "Создать аккаунт" : "Войти в аккаунт"} ${icon("arrow")}</button></form>${register ? "" : `<div class="demo"><div class="eyebrow muted">Учебные аккаунты</div><div class="actions">${["investor", "broker", "admin"].map((r, i) => btn(["Инвестор", "Брокер", "Администратор"][i], "demo", "", `data-role="${r}"`)).join("")}</div><p class="muted small" style="margin-top:12px">Выберите роль, чтобы заполнить данные демонстрационного аккаунта.</p></div>`}</div></section></div>`;
  $("#auth-form").addEventListener("submit", submitAuth);
}
async function submitAuth(event) {
  event.preventDefault();
  const form = event.currentTarget,
    button = $("button[type=submit]", form),
    values = Object.fromEntries(new FormData(form));
  button.disabled = true;
  $(".form-error", form).textContent = "";
  try {
    const mode = form.dataset.mode,
      result = await request(mode, { input: values });
    S.token = result[mode].sessionToken;
    S.user = result[mode].user;
    sessionStorage.setItem("capital.session", S.token);
    location.hash = S.user.role === "BROKER" ? "#assets" : "#overview";
    await refresh();
  } catch (error) {
    $(".form-error", form).textContent = explain(error);
  } finally {
    button.disabled = false;
  }
}
const nav = () => [
  ...(S.user.role !== "BROKER"
    ? [
        ["overview", "Обзор", "grid"],
        ["portfolios", admin() ? "Все портфели" : "Мои портфели", "wallet"],
      ]
    : []),
  ["assets", "Каталог активов", "assets"],
  ...(S.user.role !== "BROKER" ? [["reports", "Отчёты", "report"]] : []),
  ["notifications", "Уведомления", "bell"],
  ...(admin()
    ? [
        ["users", "Пользователи", "users"],
        ["categories", "Категории", "category"],
      ]
    : []),
];
function shell(content) {
  if (!S.user) return;
  let [page] = route();
  if (page === "portfolio") page = "portfolios";
  const label = nav().find((n) => n[0] === page)?.[1] || "Обзор",
    unread = S.notices.filter((n) => n.status === "UNREAD").length;
  app.innerHTML = `<aside class="sidebar"><a class="brand" href="#${S.user.role === "BROKER" ? "assets" : "overview"}"><span class="brand-mark">К</span>Капитал</a><div class="eyebrow">Личный кабинет</div><nav>${nav()
    .map(
      ([id, title, glyph]) =>
        `<a class="nav-link ${page === id ? "active" : ""}" href="#${id}">${icon(glyph)}${title}${id === "notifications" && unread ? `<span class="nav-badge">${unread}</span>` : ""}</a>`,
    )
    .join(
      "",
    )}</nav><div class="sidebar-bottom"><p><span class="dot"></span>Инвестиции под контролем</p><p>Учебная система управления<br>инвестиционным портфелем</p></div></aside><div class="workspace"><header class="topbar"><div class="breadcrumbs">Личный кабинет <span>/ &nbsp; ${label}</span></div><div class="profile"><a class="icon-btn" href="#notifications" aria-label="Уведомления">${icon("bell")}</a><span class="avatar">${e(
    S.user.name
      .split(" ")
      .slice(0, 2)
      .map((w) => w[0])
      .join(""),
  )}</span><div><div class="profile-name">${e(S.user.name)}</div><div class="profile-role">${roles[S.user.role]}</div></div><button class="logout" data-action="logout" title="Выйти" aria-label="Выйти">${icon("logout")}</button></div></header><main class="content">${content}<div class="footer-note"><span>Капитал · Ваш инвестиционный кабинет</span><span>Оценка в базовой валюте портфеля</span></div></main></div>`;
}
const head = (title, subtitle, actions = "") =>
  `<div class="page-head"><div><h1>${e(title)}</h1><p>${e(subtitle)}</p></div><div class="actions">${actions}${btn(icon("refresh"), "refresh", "", 'aria-label="Обновить данные" title="Обновить данные"')}</div></div>`;
const metric = (label, value, note, glyph, accent = false) =>
  `<div class="metric ${accent ? "accent" : ""}"><div class="metric-top">${e(label)}${icon(glyph)}</div><div class="metric-value">${value}</div><div class="metric-note">${note}</div></div>`;
function totals() {
  const groups = new Map();
  for (const p of S.portfolios) {
    const [n, f = ""] = p.currentValue.split(".");
    groups.set(
      p.baseCurrency,
      (groups.get(p.baseCurrency) || 0n) +
        BigInt(n) * 100n +
        BigInt(f.padEnd(2, "0").slice(0, 2)),
    );
  }
  return (
    [...groups]
      .map(([c, n]) =>
        money(`${n / 100n}.${String(n % 100n).padStart(2, "0")}`, c),
      )
      .join("<br>") || "0,00"
  );
}
function cards() {
  return `<div class="portfolio-grid">${S.portfolios.map((p) => `<a class="panel portfolio-card" href="#portfolio/${e(p.id)}"><div class="card-top"><span class="portfolio-icon">${icon("wallet")}</span>${badge(p.status === "ACTIVE" ? "Активный" : "Закрыт", p.status === "ACTIVE" ? "" : "gray")}</div><h3>${e(p.name)}</h3><span class="muted small">Базовая валюта · ${e(p.baseCurrency)}</span><div class="amount">${money(p.currentValue, p.baseCurrency)}</div><div class="card-bottom"><span>Доходность <b class="${tone(p.currentReturn)}">${pct(p.currentReturn)}</b></span>${icon("arrow")}</div></a>`).join("")}${investor() ? `<button class="panel portfolio-card add" data-action="create-portfolio">${icon("plus")}<h3>Новый портфель</h3><span class="small">Начните с названия и валюты</span></button>` : ""}</div>`;
}
function overview(page) {
  return (
    head(
      page === "portfolios"
        ? admin()
          ? "Все портфели"
          : "Мои портфели"
        : "Обзор инвестиций",
      "Всё важное о ваших инвестициях — в одном месте.",
      investor()
        ? btn(icon("plus") + " Создать портфель", "create-portfolio", "primary")
        : "",
    ) +
    (page === "overview"
      ? `<div class="metrics">${metric("Стоимость активов", totals(), "По валютам, без конвертации", "chart", true)}${metric("Портфели", S.portfolios.length, "Доступные вам портфели", "wallet")}${metric("Активные портфели", S.portfolios.filter((p) => p.status === "ACTIVE").length, "Открыты для новых операций", "assets")}${metric("Новые уведомления", S.notices.filter((n) => n.status === "UNREAD").length, "События ваших портфелей", "bell")}</div><div class="section-label">Ваши портфели</div>`
      : "") +
    (S.portfolios.length || investor()
      ? cards()
      : `<div class="panel">${empty("Портфелей пока нет", "Они появятся здесь после создания инвесторами.")}</div>`)
  );
}
function pagination(page, total, size, action) {
  return `<div class="pagination"><span>${total ? `${page * size + 1}–${Math.min((page + 1) * size, total)} из ${total}` : "Нет записей"}</span><div class="actions">${btn("Назад", action, "compact", `data-page="${page - 1}" ${page === 0 ? "disabled" : ""}`)}${btn("Далее", action, "compact", `data-page="${page + 1}" ${(page + 1) * size >= total ? "disabled" : ""}`)}</div></div>`;
}
function allocation(a) {
  if (!a.allocation.length)
    return empty(
      "Структура пока не сформирована",
      "Купите активы, чтобы увидеть их доли в портфеле.",
    );
  let offset = 0;
  const arcs = a.allocation
    .map((row, i) => {
      const n = Math.max(0, Math.min(100, Number(row.weight) * 100)),
        arc = `<circle cx="60" cy="60" r="45" fill="none" stroke="${colors[i % colors.length]}" stroke-width="13" pathLength="100" stroke-dasharray="${n} ${100 - n}" stroke-dashoffset="${-offset}" transform="rotate(-90 60 60)"/>`;
      offset += n;
      return arc;
    })
    .join("");
  return `<div class="allocation"><svg class="donut" viewBox="0 0 120 120" role="img" aria-label="Структура портфеля"><circle cx="60" cy="60" r="45" fill="none" stroke="#f1f4fa" stroke-width="13"/>${arcs}<text x="60" y="57" text-anchor="middle" font-size="16" font-weight="600" fill="#273b57">${a.allocation.length}</text><text x="60" y="70" text-anchor="middle" font-size="7" fill="#8a96a9">ИНСТРУМЕНТОВ</text></svg><div class="allocation-legend">${a.allocation.map((row, i) => `<div class="legend-item"><span class="dot" style="color:${colors[i % colors.length]}"></span><span class="label">${e(S.detail.positions.find((p) => p.asset.id === row.assetId)?.asset.ticker || S.detail.positions.find((p) => p.asset.id === row.assetId)?.asset.name || "Актив")}</span><b>${(Number(row.weight) * 100).toLocaleString("ru-RU", { maximumFractionDigits: 1 })}%</b></div>`).join("")}</div></div>`;
}
function reportList(rows) {
  return rows.length
    ? rows
        .map(
          (r) =>
            `<div class="report-card"><span class="notice-icon">${icon("report")}</span><div class="report-info"><h3>Инвестиционный отчёт</h3><p>${date(r.period.from)} — ${date(r.period.to)} · Создан ${date(r.generatedAt)}</p></div>${badge(r.status === "READY" ? "Готов" : "Ошибка", r.status === "READY" ? "" : "red")}${btn("Открыть", "open-report", "compact", `data-id="${e(r.id)}"`)}</div>`,
        )
        .join("")
    : empty(
        "Отчётов пока нет",
        "Выберите портфель и период для первого отчёта.",
      );
}
function detailView() {
  const p = portfolio();
  if (!p)
    return (
      head("Портфель", "Выберите портфель в списке.") +
      empty("Портфель не найден", "Возможно, у вас нет доступа к нему.")
    );
  const actions =
    investor() && p.status === "ACTIVE"
      ? btn(icon("plus") + " Пополнить", "deposit", "soft") +
        btn("Вывести", "withdraw") +
        btn(icon("plus") + " Купить актив", "buy", "primary")
      : "";
  const title = head(
    p.name,
    `Базовая валюта ${p.baseCurrency} · ${p.status === "ACTIVE" ? "Активный портфель" : "Портфель закрыт"}`,
    actions,
  );
  if (!S.detail)
    return (
      title +
      `<div class="panel">${empty("Данные обновляются", "Подготавливаем аналитику портфеля. Обычно это занимает несколько секунд.", btn("Обновить", "refresh", "soft"))}</div>`
    );
  const a = S.detail.analytics;
  const metrics = `<div class="metrics">${metric("Стоимость активов", money(a.currentValue, p.baseCurrency), "Текущая рыночная оценка", "chart", true)}${metric("Свободные средства", money(a.cashBalance, p.baseCurrency), "Доступны для покупки и вывода", "wallet")}${metric("Финансовый результат", `<span class="${tone(a.financialResult)}">${money(a.financialResult, p.baseCurrency)}</span>`, "С учётом совершённых сделок", "up")}${metric("Доходность", `<span class="${tone(a.returnRate)}">${pct(a.returnRate)}</span>`, "Относительно чистых вложений", "chart")}</div>`;
  const positions = S.detail.positions.filter((r) => Number(r.quantity) > 0);
  const positionsTable = positions.length
    ? table(
        ["Инструмент", "Количество", "Средняя цена", "Стоимость", ""],
        positions.map(
          (r) =>
            `<tr><td>${assetCell(r.asset)}</td><td>${num(r.quantity, 0)}</td><td>${money(r.averagePrice, p.baseCurrency)}</td><td><b>${money(r.currentValue, p.baseCurrency)}</b></td><td>${investor() && p.status === "ACTIVE" && r.asset.status === "ACTIVE" ? btn("Продать", "sell", "compact", `data-id="${e(r.asset.id)}"`) : ""}</td></tr>`,
        ),
      )
    : empty(
        "Начните с первой инвестиции",
        "Пополните портфель и выберите инструмент в его базовой валюте.",
        investor() ? btn("Купить актив", "buy", "soft") : "",
      );
  let bottom = "";
  if (S.tab === "funds")
    bottom = S.funds.length
      ? table(
          ["Операция", "Дата", "Сумма", "Статус"],
          S.funds.map(
            (r) =>
              `<tr><td>${badge(r.type === "DEPOSIT" ? "Пополнение" : "Вывод", r.type === "DEPOSIT" ? "blue" : "gray")}</td><td>${when(r.occurredAt)}</td><td>${r.type === "DEPOSIT" ? "+" : "−"} ${money(r.amount, r.currency)}</td><td>${badge(r.status === "COMPLETED" ? "Выполнено" : "Отклонено", r.status === "COMPLETED" ? "" : "red")}</td></tr>`,
          ),
        )
      : empty(
          "Денежных операций пока нет",
          "Здесь будут пополнения и выводы средств.",
        );
  if (S.tab === "trades")
    bottom =
      `<div class="toolbar">${select(
        "trade-type",
        [
          ["", "Все сделки"],
          ["BUY", "Покупки"],
          ["SELL", "Продажи"],
        ],
        S.tradeType,
      )}</div>` +
      (S.trades.length
        ? table(
            ["Инструмент", "Операция", "Количество", "Цена", "Сумма", "Дата"],
            S.trades.map(
              (r) =>
                `<tr><td>${assetCell(r.asset)}</td><td>${badge(r.type === "BUY" ? "Покупка" : "Продажа", r.type === "BUY" ? "blue" : "")}</td><td>${num(r.quantity, 0)}</td><td>${money(r.dealPrice, r.asset.currency)}</td><td>${money(r.amount, r.asset.currency)}</td><td>${when(r.occurredAt)}</td></tr>`,
            ),
          ) + pagination(S.tradePage, S.tradeTotal, 10, "trade-page")
        : empty("Сделок пока нет", "Здесь появится история покупок и продаж."));
  if (S.tab === "reports") bottom = reportList(S.detail.reports);
  return (
    title +
    metrics +
    `<div class="grid-two"><section class="panel"><div class="panel-head"><div><h2>Состав портфеля</h2><p>Ваши инструменты и текущая стоимость</p></div>${badge(p.baseCurrency, "gray")}</div>${positionsTable}</section><section class="panel"><div class="panel-head"><div><h2>Структура активов</h2><p>Доли по текущей стоимости</p></div></div><div class="panel-body">${allocation(a)}<div class="info-note">Чистые вложения: <b>${money(a.investmentBase, p.baseCurrency)}</b><br>Активы и деньги: <b>${money(a.netAssetValue, p.baseCurrency)}</b></div></div></section></div><section class="panel"><div class="panel-head"><h2>История и документы</h2>${btn("Создать отчёт", "report", "soft")}</div><div class="panel-body" style="padding-bottom:0"><div class="view-tabs">${[
      ["trades", "Сделки"],
      ["funds", "Движение средств"],
      ["reports", "Отчёты"],
    ]
      .map(
        ([id, label]) =>
          `<button data-action="tab" data-id="${id}" class="${S.tab === id ? "active" : ""}">${label}</button>`,
      )
      .join(
        "",
      )}</div></div>${bottom || empty("История портфеля", "Выберите вкладку для просмотра операций и документов.")}</section><div class="info-note" style="margin-top:18px">Данные на ${e(when(a.updatedAt))}. После операции показатели и уведомления могут обновляться несколько секунд.</div>`
  );
}
