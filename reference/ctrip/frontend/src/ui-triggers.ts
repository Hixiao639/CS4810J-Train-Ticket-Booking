import type { UiTriggerHandler } from "./ui-runtime";
import { handle as prefetchLists } from "./triggers/tr-prefetch-lists";
import { handle as trigger0 } from "./triggers/tr-zz-load-base";
import { handle as trigger1 } from "./triggers/tr-add-return";
import { handle as trigger2 } from "./triggers/tr-airport-letter";
import { handle as trigger3 } from "./triggers/tr-airport-tab";
import { handle as trigger4 } from "./triggers/tr-book";
import { handle as trigger5 } from "./triggers/tr-booking-toggle";
import { handle as trigger6 } from "./triggers/tr-calendar-day";
import { handle as trigger7 } from "./triggers/tr-calendar-open";
import { handle as trigger8 } from "./triggers/tr-cancel-confirm";
import { handle as trigger9 } from "./triggers/tr-children";
import { handle as trigger10 } from "./triggers/tr-city-group";
import { handle as trigger11 } from "./triggers/tr-city-open";
import { handle as trigger12 } from "./triggers/tr-city-pick";
import { handle as trigger13 } from "./triggers/tr-common-toggle";
import { handle as trigger14 } from "./triggers/tr-confirm-delete";
import { handle as trigger15 } from "./triggers/tr-confirm-keep";
import { handle as trigger16 } from "./triggers/tr-datebar-day";
import { handle as trigger17 } from "./triggers/tr-datebar-shift";
import { handle as trigger18 } from "./triggers/tr-delete-selected";
import { handle as trigger19 } from "./triggers/tr-dlg-save";
import { handle as trigger20 } from "./triggers/tr-extra";
import { handle as trigger21 } from "./triggers/tr-fares-toggle";
import { handle as trigger22 } from "./triggers/tr-filter-nonstop";
import { handle as trigger23 } from "./triggers/tr-form-cancel";
import { handle as trigger24 } from "./triggers/tr-form-open";
import { handle as trigger25 } from "./triggers/tr-form-save";
import { handle as trigger26 } from "./triggers/tr-frequent";
import { handle as trigger27 } from "./triggers/tr-history-route";
import { handle as trigger28 } from "./triggers/tr-item-delete";
import { handle as trigger29 } from "./triggers/tr-item-edit";
import { handle as trigger30 } from "./triggers/tr-item-view";
import { handle as trigger31 } from "./triggers/tr-list-search";
import { handle as trigger32 } from "./triggers/tr-list-select";
import { handle as trigger33 } from "./triggers/tr-load-address";
import { handle as trigger34 } from "./triggers/tr-load-airport";
import { handle as trigger35 } from "./triggers/tr-load-booking";
import { handle as trigger36 } from "./triggers/tr-load-home";
import { handle as trigger37 } from "./triggers/tr-load-list";
import { handle as trigger38 } from "./triggers/tr-load-login";
import { handle as trigger39 } from "./triggers/tr-load-order";
import { handle as trigger40 } from "./triggers/tr-load-orders";
import { handle as trigger41 } from "./triggers/tr-load-payment";
import { handle as trigger42 } from "./triggers/tr-load-profile";
import { handle as trigger43 } from "./triggers/tr-load-register";
import { handle as trigger44 } from "./triggers/tr-load-results";
import { handle as trigger45 } from "./triggers/tr-load-security-change";
import { handle as trigger46 } from "./triggers/tr-load-status";
import { handle as trigger47 } from "./triggers/tr-load-vouchers";
import { handle as trigger48 } from "./triggers/tr-login-mode";
import { handle as trigger49 } from "./triggers/tr-login-send";
import { handle as trigger50 } from "./triggers/tr-login-submit";
import { handle as trigger51 } from "./triggers/tr-logout";
import { handle as trigger52 } from "./triggers/tr-modify-search";
import { handle as trigger53 } from "./triggers/tr-monthly";
import { handle as trigger54 } from "./triggers/tr-nav-menu";
import { handle as trigger55 } from "./triggers/tr-order-cancel";
import { handle as trigger56 } from "./triggers/tr-order-pay";
import { handle as trigger57 } from "./triggers/tr-order-rules";
import { handle as trigger58 } from "./triggers/tr-order-search";
import { handle as trigger59 } from "./triggers/tr-order-view";
import { handle as trigger60 } from "./triggers/tr-orders-tab";
import { handle as trigger61 } from "./triggers/tr-pax-id";
import { handle as trigger62 } from "./triggers/tr-pay";
import { handle as trigger63 } from "./triggers/tr-pf-cancel";
import { handle as trigger64 } from "./triggers/tr-pf-edit";
import { handle as trigger65 } from "./triggers/tr-pf-save";
import { handle as trigger66 } from "./triggers/tr-reg-agree";
import { handle as trigger67 } from "./triggers/tr-reg-complete";
import { handle as trigger68 } from "./triggers/tr-reg-decline";
import { handle as trigger69 } from "./triggers/tr-reg-next";
import { handle as trigger70 } from "./triggers/tr-reg-send";
import { handle as trigger71 } from "./triggers/tr-search";
import { handle as trigger72 } from "./triggers/tr-sec-email-code";
import { handle as trigger73 } from "./triggers/tr-sec-submit";
import { handle as trigger74 } from "./triggers/tr-sort";
import { handle as trigger75 } from "./triggers/tr-status-clear";
import { handle as trigger76 } from "./triggers/tr-status-history";
import { handle as trigger77 } from "./triggers/tr-status-mode";
import { handle as trigger78 } from "./triggers/tr-status-search";
import { handle as trigger79 } from "./triggers/tr-status-swap";
import { handle as trigger80 } from "./triggers/tr-submit-order";
import { handle as trigger81 } from "./triggers/tr-swap";
import { handle as trigger82 } from "./triggers/tr-trip";
import { handle as trigger83 } from "./triggers/tr-vouchers-more";
import { handle as trigger84 } from "./triggers/tr-vouchers-tab";

export const handlers: Record<string, UiTriggerHandler> = {
  "TR-prefetch-lists": prefetchLists,
  "TR-zz-load-base": trigger0,
  "TR-add-return": trigger1,
  "TR-airport-letter": trigger2,
  "TR-airport-tab": trigger3,
  "TR-book": trigger4,
  "TR-booking-toggle": trigger5,
  "TR-calendar-day": trigger6,
  "TR-calendar-open": trigger7,
  "TR-cancel-confirm": trigger8,
  "TR-children": trigger9,
  "TR-city-group": trigger10,
  "TR-city-open": trigger11,
  "TR-city-pick": trigger12,
  "TR-common-toggle": trigger13,
  "TR-confirm-delete": trigger14,
  "TR-confirm-keep": trigger15,
  "TR-datebar-day": trigger16,
  "TR-datebar-shift": trigger17,
  "TR-delete-selected": trigger18,
  "TR-dlg-save": trigger19,
  "TR-extra": trigger20,
  "TR-fares-toggle": trigger21,
  "TR-filter-nonstop": trigger22,
  "TR-form-cancel": trigger23,
  "TR-form-open": trigger24,
  "TR-form-save": trigger25,
  "TR-frequent": trigger26,
  "TR-history-route": trigger27,
  "TR-item-delete": trigger28,
  "TR-item-edit": trigger29,
  "TR-item-view": trigger30,
  "TR-list-search": trigger31,
  "TR-list-select": trigger32,
  "TR-load-address": trigger33,
  "TR-load-airport": trigger34,
  "TR-load-booking": trigger35,
  "TR-load-home": trigger36,
  "TR-load-list": trigger37,
  "TR-load-login": trigger38,
  "TR-load-order": trigger39,
  "TR-load-orders": trigger40,
  "TR-load-payment": trigger41,
  "TR-load-profile": trigger42,
  "TR-load-register": trigger43,
  "TR-load-results": trigger44,
  "TR-load-security-change": trigger45,
  "TR-load-status": trigger46,
  "TR-load-vouchers": trigger47,
  "TR-login-mode": trigger48,
  "TR-login-send": trigger49,
  "TR-login-submit": trigger50,
  "TR-logout": trigger51,
  "TR-modify-search": trigger52,
  "TR-monthly": trigger53,
  "TR-nav-menu": trigger54,
  "TR-order-cancel": trigger55,
  "TR-order-pay": trigger56,
  "TR-order-rules": trigger57,
  "TR-order-search": trigger58,
  "TR-order-view": trigger59,
  "TR-orders-tab": trigger60,
  "TR-pax-id": trigger61,
  "TR-pay": trigger62,
  "TR-pf-cancel": trigger63,
  "TR-pf-edit": trigger64,
  "TR-pf-save": trigger65,
  "TR-reg-agree": trigger66,
  "TR-reg-complete": trigger67,
  "TR-reg-decline": trigger68,
  "TR-reg-next": trigger69,
  "TR-reg-send": trigger70,
  "TR-search": trigger71,
  "TR-sec-email-code": trigger72,
  "TR-sec-submit": trigger73,
  "TR-sort": trigger74,
  "TR-status-clear": trigger75,
  "TR-status-history": trigger76,
  "TR-status-mode": trigger77,
  "TR-status-search": trigger78,
  "TR-status-swap": trigger79,
  "TR-submit-order": trigger80,
  "TR-swap": trigger81,
  "TR-trip": trigger82,
  "TR-vouchers-more": trigger83,
  "TR-vouchers-tab": trigger84,
};
