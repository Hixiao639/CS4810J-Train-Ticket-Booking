import type { UiTriggerHandler } from "./ui-runtime";
import { handle as trigger0 } from "./triggers/tr-banner-next";
import { handle as trigger1 } from "./triggers/tr-book";
import { handle as trigger2 } from "./triggers/tr-book-back";
import { handle as trigger3 } from "./triggers/tr-book-passenger";
import { handle as trigger4 } from "./triggers/tr-book-remove";
import { handle as trigger5 } from "./triggers/tr-book-row";
import { handle as trigger6 } from "./triggers/tr-cancel-confirm";
import { handle as trigger7 } from "./triggers/tr-city-pick";
import { handle as trigger8 } from "./triggers/tr-confirm-edit";
import { handle as trigger9 } from "./triggers/tr-confirm-submit";
import { handle as trigger10 } from "./triggers/tr-date-pick";
import { handle as trigger11 } from "./triggers/tr-filter-type";
import { handle as trigger12 } from "./triggers/tr-info-edit";
import { handle as trigger13 } from "./triggers/tr-info-save";
import { handle as trigger14 } from "./triggers/tr-load-booking";
import { handle as trigger15 } from "./triggers/tr-load-center";
import { handle as trigger16 } from "./triggers/tr-load-home";
import { handle as trigger17 } from "./triggers/tr-load-info";
import { handle as trigger18 } from "./triggers/tr-load-login";
import { handle as trigger19 } from "./triggers/tr-load-orders";
import { handle as trigger20 } from "./triggers/tr-load-passengers";
import { handle as trigger21 } from "./triggers/tr-load-password";
import { handle as trigger22 } from "./triggers/tr-load-payment";
import { handle as trigger23 } from "./triggers/tr-load-recovery";
import { handle as trigger24 } from "./triggers/tr-load-register";
import { handle as trigger25 } from "./triggers/tr-load-results";
import { handle as trigger26 } from "./triggers/tr-load-security";
import { handle as trigger27 } from "./triggers/tr-login";
import { handle as trigger28 } from "./triggers/tr-mailbox-edit";
import { handle as trigger29 } from "./triggers/tr-mailbox-save";
import { handle as trigger30 } from "./triggers/tr-mobile-cancel";
import { handle as trigger31 } from "./triggers/tr-mobile-save";
import { handle as trigger32 } from "./triggers/tr-order-cancel";
import { handle as trigger33 } from "./triggers/tr-order-pay";
import { handle as trigger34 } from "./triggers/tr-order-refund";
import { handle as trigger35 } from "./triggers/tr-orders-search";
import { handle as trigger36 } from "./triggers/tr-orders-tab";
import { handle as trigger37 } from "./triggers/tr-pax-add";
import { handle as trigger38 } from "./triggers/tr-pax-all";
import { handle as trigger39 } from "./triggers/tr-pax-clear";
import { handle as trigger40 } from "./triggers/tr-pax-delete";
import { handle as trigger41 } from "./triggers/tr-pax-delete-confirm";
import { handle as trigger42 } from "./triggers/tr-pax-dialog-cancel";
import { handle as trigger43 } from "./triggers/tr-pax-save";
import { handle as trigger44 } from "./triggers/tr-pax-search";
import { handle as trigger45 } from "./triggers/tr-pax-select";
import { handle as trigger46 } from "./triggers/tr-pay";
import { handle as trigger47 } from "./triggers/tr-pay-cancel";
import { handle as trigger48 } from "./triggers/tr-picker-input";
import { handle as trigger49 } from "./triggers/tr-picker-open";
import { handle as trigger50 } from "./triggers/tr-picker-tab";
import { handle as trigger51 } from "./triggers/tr-place-order";
import { handle as trigger52 } from "./triggers/tr-plan-sort";
import { handle as trigger53 } from "./triggers/tr-pw-cancel";
import { handle as trigger54 } from "./triggers/tr-pw-save";
import { handle as trigger55 } from "./triggers/tr-quick-close";
import { handle as trigger56 } from "./triggers/tr-quick-login";
import { handle as trigger57 } from "./triggers/tr-recover";
import { handle as trigger58 } from "./triggers/tr-refund-confirm";
import { handle as trigger59 } from "./triggers/tr-register";
import { handle as trigger60 } from "./triggers/tr-search";
import { handle as trigger61 } from "./triggers/tr-sign-out";
import { handle as trigger62 } from "./triggers/tr-sort";
import { handle as trigger63 } from "./triggers/tr-travel-date";
import { handle as trigger64 } from "./triggers/tr-zz-load-base";

export const handlers: Record<string, UiTriggerHandler> = {
  "TR-banner-next": trigger0,
  "TR-book": trigger1,
  "TR-book-back": trigger2,
  "TR-book-passenger": trigger3,
  "TR-book-remove": trigger4,
  "TR-book-row": trigger5,
  "TR-cancel-confirm": trigger6,
  "TR-city-pick": trigger7,
  "TR-confirm-edit": trigger8,
  "TR-confirm-submit": trigger9,
  "TR-date-pick": trigger10,
  "TR-filter-type": trigger11,
  "TR-info-edit": trigger12,
  "TR-info-save": trigger13,
  "TR-load-booking": trigger14,
  "TR-load-center": trigger15,
  "TR-load-home": trigger16,
  "TR-load-info": trigger17,
  "TR-load-login": trigger18,
  "TR-load-orders": trigger19,
  "TR-load-passengers": trigger20,
  "TR-load-password": trigger21,
  "TR-load-payment": trigger22,
  "TR-load-recovery": trigger23,
  "TR-load-register": trigger24,
  "TR-load-results": trigger25,
  "TR-load-security": trigger26,
  "TR-login": trigger27,
  "TR-mailbox-edit": trigger28,
  "TR-mailbox-save": trigger29,
  "TR-mobile-cancel": trigger30,
  "TR-mobile-save": trigger31,
  "TR-order-cancel": trigger32,
  "TR-order-pay": trigger33,
  "TR-order-refund": trigger34,
  "TR-orders-search": trigger35,
  "TR-orders-tab": trigger36,
  "TR-pax-add": trigger37,
  "TR-pax-all": trigger38,
  "TR-pax-clear": trigger39,
  "TR-pax-delete": trigger40,
  "TR-pax-delete-confirm": trigger41,
  "TR-pax-dialog-cancel": trigger42,
  "TR-pax-save": trigger43,
  "TR-pax-search": trigger44,
  "TR-pax-select": trigger45,
  "TR-pay": trigger46,
  "TR-pay-cancel": trigger47,
  "TR-picker-input": trigger48,
  "TR-picker-open": trigger49,
  "TR-picker-tab": trigger50,
  "TR-place-order": trigger51,
  "TR-plan-sort": trigger52,
  "TR-pw-cancel": trigger53,
  "TR-pw-save": trigger54,
  "TR-quick-close": trigger55,
  "TR-quick-login": trigger56,
  "TR-recover": trigger57,
  "TR-refund-confirm": trigger58,
  "TR-register": trigger59,
  "TR-search": trigger60,
  "TR-sign-out": trigger61,
  "TR-sort": trigger62,
  "TR-travel-date": trigger63,
  "TR-zz-load-base": trigger64,
};
