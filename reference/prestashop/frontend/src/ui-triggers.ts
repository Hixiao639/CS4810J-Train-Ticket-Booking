import type { UiTriggerHandler } from "./ui-runtime";
import { handle as trigger0 } from "./triggers/tr-add-to-cart";
import { handle as trigger1 } from "./triggers/tr-added-close";
import { handle as trigger2 } from "./triggers/tr-address-create";
import { handle as trigger3 } from "./triggers/tr-address-delete";
import { handle as trigger4 } from "./triggers/tr-address-save";
import { handle as trigger5 } from "./triggers/tr-address-update";
import { handle as trigger6 } from "./triggers/tr-cart-checkout";
import { handle as trigger7 } from "./triggers/tr-cart-delete";
import { handle as trigger8 } from "./triggers/tr-cart-quantity";
import { handle as trigger9 } from "./triggers/tr-cart-step";
import { handle as trigger10 } from "./triggers/tr-co-address-cancel";
import { handle as trigger11 } from "./triggers/tr-co-address-edit";
import { handle as trigger12 } from "./triggers/tr-co-address-new";
import { handle as trigger13 } from "./triggers/tr-co-address-save";
import { handle as trigger14 } from "./triggers/tr-co-addresses";
import { handle as trigger15 } from "./triggers/tr-co-edit-step";
import { handle as trigger16 } from "./triggers/tr-co-personal";
import { handle as trigger17 } from "./triggers/tr-co-place";
import { handle as trigger18 } from "./triggers/tr-co-shipping";
import { handle as trigger19 } from "./triggers/tr-co-terms-link";
import { handle as trigger20 } from "./triggers/tr-confirmation-continue";
import { handle as trigger21 } from "./triggers/tr-filter";
import { handle as trigger22 } from "./triggers/tr-filter-clear";
import { handle as trigger23 } from "./triggers/tr-filter-min";
import { handle as trigger24 } from "./triggers/tr-info-save";
import { handle as trigger25 } from "./triggers/tr-load-address-form";
import { handle as trigger26 } from "./triggers/tr-load-addresses";
import { handle as trigger27 } from "./triggers/tr-load-base";
import { handle as trigger28 } from "./triggers/tr-load-category";
import { handle as trigger29 } from "./triggers/tr-load-checkout";
import { handle as trigger30 } from "./triggers/tr-load-confirmation";
import { handle as trigger31 } from "./triggers/tr-load-home";
import { handle as trigger32 } from "./triggers/tr-load-information";
import { handle as trigger33 } from "./triggers/tr-load-orders";
import { handle as trigger34 } from "./triggers/tr-load-product";
import { handle as trigger35 } from "./triggers/tr-load-search";
import { handle as trigger36 } from "./triggers/tr-load-wishlist";
import { handle as trigger37 } from "./triggers/tr-load-wishlists";
import { handle as trigger38 } from "./triggers/tr-login-show";
import { handle as trigger39 } from "./triggers/tr-login-submit";
import { handle as trigger40 } from "./triggers/tr-menu";
import { handle as trigger41 } from "./triggers/tr-page";
import { handle as trigger42 } from "./triggers/tr-product-tab";
import { handle as trigger43 } from "./triggers/tr-prompt-close";
import { handle as trigger44 } from "./triggers/tr-quantity-step";
import { handle as trigger45 } from "./triggers/tr-quick-close";
import { handle as trigger46 } from "./triggers/tr-quick-view";
import { handle as trigger47 } from "./triggers/tr-recovery";
import { handle as trigger48 } from "./triggers/tr-register";
import { handle as trigger49 } from "./triggers/tr-reorder";
import { handle as trigger50 } from "./triggers/tr-search-input";
import { handle as trigger51 } from "./triggers/tr-search-submit";
import { handle as trigger52 } from "./triggers/tr-sign-out";
import { handle as trigger53 } from "./triggers/tr-signin-prompt";
import { handle as trigger54 } from "./triggers/tr-thumbnail";
import { handle as trigger55 } from "./triggers/tr-wl-add";
import { handle as trigger56 } from "./triggers/tr-wl-cancel";
import { handle as trigger57 } from "./triggers/tr-wl-create";
import { handle as trigger58 } from "./triggers/tr-wl-delete";
import { handle as trigger59 } from "./triggers/tr-wl-edit";
import { handle as trigger60 } from "./triggers/tr-wl-remove";
import { handle as trigger61 } from "./triggers/tr-wl-save";
import { handle as trigger62 } from "./triggers/tr-zoom";

export const handlers: Record<string, UiTriggerHandler> = {
  "TR-add-to-cart": trigger0,
  "TR-added-close": trigger1,
  "TR-address-create": trigger2,
  "TR-address-delete": trigger3,
  "TR-address-save": trigger4,
  "TR-address-update": trigger5,
  "TR-cart-checkout": trigger6,
  "TR-cart-delete": trigger7,
  "TR-cart-quantity": trigger8,
  "TR-cart-step": trigger9,
  "TR-co-address-cancel": trigger10,
  "TR-co-address-edit": trigger11,
  "TR-co-address-new": trigger12,
  "TR-co-address-save": trigger13,
  "TR-co-addresses": trigger14,
  "TR-co-edit-step": trigger15,
  "TR-co-personal": trigger16,
  "TR-co-place": trigger17,
  "TR-co-shipping": trigger18,
  "TR-co-terms-link": trigger19,
  "TR-confirmation-continue": trigger20,
  "TR-filter": trigger21,
  "TR-filter-clear": trigger22,
  "TR-filter-min": trigger23,
  "TR-info-save": trigger24,
  "TR-load-address-form": trigger25,
  "TR-load-addresses": trigger26,
  "TR-load-base": trigger27,
  "TR-load-category": trigger28,
  "TR-load-checkout": trigger29,
  "TR-load-confirmation": trigger30,
  "TR-load-home": trigger31,
  "TR-load-information": trigger32,
  "TR-load-orders": trigger33,
  "TR-load-product": trigger34,
  "TR-load-search": trigger35,
  "TR-load-wishlist": trigger36,
  "TR-load-wishlists": trigger37,
  "TR-login-show": trigger38,
  "TR-login-submit": trigger39,
  "TR-menu": trigger40,
  "TR-page": trigger41,
  "TR-product-tab": trigger42,
  "TR-prompt-close": trigger43,
  "TR-quantity-step": trigger44,
  "TR-quick-close": trigger45,
  "TR-quick-view": trigger46,
  "TR-recovery": trigger47,
  "TR-register": trigger48,
  "TR-reorder": trigger49,
  "TR-search-input": trigger50,
  "TR-search-submit": trigger51,
  "TR-sign-out": trigger52,
  "TR-signin-prompt": trigger53,
  "TR-thumbnail": trigger54,
  "TR-wl-add": trigger55,
  "TR-wl-cancel": trigger56,
  "TR-wl-create": trigger57,
  "TR-wl-delete": trigger58,
  "TR-wl-edit": trigger59,
  "TR-wl-remove": trigger60,
  "TR-wl-save": trigger61,
  "TR-zoom": trigger62,
};
