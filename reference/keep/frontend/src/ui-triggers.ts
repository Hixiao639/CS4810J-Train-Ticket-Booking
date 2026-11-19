import type { UiTriggerHandler } from "./ui-runtime";
import { handle as trigger0 } from "./triggers/tr-editor-close";
import { handle as trigger1 } from "./triggers/tr-editor-color";
import { handle as trigger2 } from "./triggers/tr-editor-labels";
import { handle as trigger3 } from "./triggers/tr-editor-pin";
import { handle as trigger4 } from "./triggers/tr-empty-trash";
import { handle as trigger5 } from "./triggers/tr-label-create";
import { handle as trigger6 } from "./triggers/tr-label-delete";
import { handle as trigger7 } from "./triggers/tr-label-save";
import { handle as trigger8 } from "./triggers/tr-labels-done";
import { handle as trigger9 } from "./triggers/tr-load-workspace";
import { handle as trigger10 } from "./triggers/tr-menu-delete";
import { handle as trigger11 } from "./triggers/tr-menu-labels";
import { handle as trigger12 } from "./triggers/tr-nav-archived";
import { handle as trigger13 } from "./triggers/tr-nav-label";
import { handle as trigger14 } from "./triggers/tr-nav-notes";
import { handle as trigger15 } from "./triggers/tr-nav-trash";
import { handle as trigger16 } from "./triggers/tr-note-archive";
import { handle as trigger17 } from "./triggers/tr-note-color";
import { handle as trigger18 } from "./triggers/tr-note-labels-done";
import { handle as trigger19 } from "./triggers/tr-note-labels-option";
import { handle as trigger20 } from "./triggers/tr-note-more";
import { handle as trigger21 } from "./triggers/tr-note-pin";
import { handle as trigger22 } from "./triggers/tr-note-restore";
import { handle as trigger23 } from "./triggers/tr-note-unarchive";
import { handle as trigger24 } from "./triggers/tr-notice-dismiss";
import { handle as trigger25 } from "./triggers/tr-notice-undo";
import { handle as trigger26 } from "./triggers/tr-open-label-manager";
import { handle as trigger27 } from "./triggers/tr-open-note";
import { handle as trigger28 } from "./triggers/tr-open-settings";
import { handle as trigger29 } from "./triggers/tr-pick-color";
import { handle as trigger30 } from "./triggers/tr-search-focus";
import { handle as trigger31 } from "./triggers/tr-settings-cancel";
import { handle as trigger32 } from "./triggers/tr-settings-menu";
import { handle as trigger33 } from "./triggers/tr-settings-option";
import { handle as trigger34 } from "./triggers/tr-settings-save";
import { handle as trigger35 } from "./triggers/tr-suggested-filter";
import { handle as trigger36 } from "./triggers/tr-take-note";
import { handle as trigger37 } from "./triggers/tr-toggle-layout";
import { handle as trigger38 } from "./triggers/tr-toggle-sidebar";

export const handlers: Record<string, UiTriggerHandler> = {
  "TR-editor-close": trigger0,
  "TR-editor-color": trigger1,
  "TR-editor-labels": trigger2,
  "TR-editor-pin": trigger3,
  "TR-empty-trash": trigger4,
  "TR-label-create": trigger5,
  "TR-label-delete": trigger6,
  "TR-label-save": trigger7,
  "TR-labels-done": trigger8,
  "TR-load-workspace": trigger9,
  "TR-menu-delete": trigger10,
  "TR-menu-labels": trigger11,
  "TR-nav-archived": trigger12,
  "TR-nav-label": trigger13,
  "TR-nav-notes": trigger14,
  "TR-nav-trash": trigger15,
  "TR-note-archive": trigger16,
  "TR-note-color": trigger17,
  "TR-note-labels-done": trigger18,
  "TR-note-labels-option": trigger19,
  "TR-note-more": trigger20,
  "TR-note-pin": trigger21,
  "TR-note-restore": trigger22,
  "TR-note-unarchive": trigger23,
  "TR-notice-dismiss": trigger24,
  "TR-notice-undo": trigger25,
  "TR-open-label-manager": trigger26,
  "TR-open-note": trigger27,
  "TR-open-settings": trigger28,
  "TR-pick-color": trigger29,
  "TR-search-focus": trigger30,
  "TR-settings-cancel": trigger31,
  "TR-settings-menu": trigger32,
  "TR-settings-option": trigger33,
  "TR-settings-save": trigger34,
  "TR-suggested-filter": trigger35,
  "TR-take-note": trigger36,
  "TR-toggle-layout": trigger37,
  "TR-toggle-sidebar": trigger38,
};
