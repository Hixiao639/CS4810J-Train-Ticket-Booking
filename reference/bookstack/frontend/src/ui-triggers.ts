import type { UiTriggerHandler } from "./ui-runtime";
import { handle as trigger0 } from "./triggers/tr-book-confirm-delete";
import { handle as trigger1 } from "./triggers/tr-book-create-cancel";
import { handle as trigger2 } from "./triggers/tr-book-create-save";
import { handle as trigger3 } from "./triggers/tr-book-edit";
import { handle as trigger4 } from "./triggers/tr-book-edit-cancel";
import { handle as trigger5 } from "./triggers/tr-book-edit-save";
import { handle as trigger6 } from "./triggers/tr-chapter-create-cancel";
import { handle as trigger7 } from "./triggers/tr-chapter-create-save";
import { handle as trigger8 } from "./triggers/tr-chapter-new-page";
import { handle as trigger9 } from "./triggers/tr-confirm-cancel";
import { handle as trigger10 } from "./triggers/tr-draft-confirm-delete";
import { handle as trigger11 } from "./triggers/tr-favorite";
import { handle as trigger12 } from "./triggers/tr-load-book";
import { handle as trigger13 } from "./triggers/tr-load-book-edit";
import { handle as trigger14 } from "./triggers/tr-load-books";
import { handle as trigger15 } from "./triggers/tr-load-chapter";
import { handle as trigger16 } from "./triggers/tr-load-favorites";
import { handle as trigger17 } from "./triggers/tr-load-home";
import { handle as trigger18 } from "./triggers/tr-load-page";
import { handle as trigger19 } from "./triggers/tr-load-page-edit";
import { handle as trigger20 } from "./triggers/tr-load-session";
import { handle as trigger21 } from "./triggers/tr-load-shelf";
import { handle as trigger22 } from "./triggers/tr-load-shelf-edit";
import { handle as trigger23 } from "./triggers/tr-load-shelves";
import { handle as trigger24 } from "./triggers/tr-login";
import { handle as trigger25 } from "./triggers/tr-logout";
import { handle as trigger26 } from "./triggers/tr-new-book";
import { handle as trigger27 } from "./triggers/tr-new-chapter";
import { handle as trigger28 } from "./triggers/tr-new-page";
import { handle as trigger29 } from "./triggers/tr-new-shelf";
import { handle as trigger30 } from "./triggers/tr-page-cancel";
import { handle as trigger31 } from "./triggers/tr-page-edit";
import { handle as trigger32 } from "./triggers/tr-page-save";
import { handle as trigger33 } from "./triggers/tr-shelf-confirm-delete";
import { handle as trigger34 } from "./triggers/tr-shelf-create-book";
import { handle as trigger35 } from "./triggers/tr-shelf-create-cancel";
import { handle as trigger36 } from "./triggers/tr-shelf-create-save";
import { handle as trigger37 } from "./triggers/tr-shelf-delete";
import { handle as trigger38 } from "./triggers/tr-shelf-edit";
import { handle as trigger39 } from "./triggers/tr-shelf-edit-cancel";
import { handle as trigger40 } from "./triggers/tr-shelf-edit-save";

export const handlers: Record<string, UiTriggerHandler> = {
  "TR-book-confirm-delete": trigger0,
  "TR-book-create-cancel": trigger1,
  "TR-book-create-save": trigger2,
  "TR-book-edit": trigger3,
  "TR-book-edit-cancel": trigger4,
  "TR-book-edit-save": trigger5,
  "TR-chapter-create-cancel": trigger6,
  "TR-chapter-create-save": trigger7,
  "TR-chapter-new-page": trigger8,
  "TR-confirm-cancel": trigger9,
  "TR-draft-confirm-delete": trigger10,
  "TR-favorite": trigger11,
  "TR-load-book": trigger12,
  "TR-load-book-edit": trigger13,
  "TR-load-books": trigger14,
  "TR-load-chapter": trigger15,
  "TR-load-favorites": trigger16,
  "TR-load-home": trigger17,
  "TR-load-page": trigger18,
  "TR-load-page-edit": trigger19,
  "TR-load-session": trigger20,
  "TR-load-shelf": trigger21,
  "TR-load-shelf-edit": trigger22,
  "TR-load-shelves": trigger23,
  "TR-login": trigger24,
  "TR-logout": trigger25,
  "TR-new-book": trigger26,
  "TR-new-chapter": trigger27,
  "TR-new-page": trigger28,
  "TR-new-shelf": trigger29,
  "TR-page-cancel": trigger30,
  "TR-page-edit": trigger31,
  "TR-page-save": trigger32,
  "TR-shelf-confirm-delete": trigger33,
  "TR-shelf-create-book": trigger34,
  "TR-shelf-create-cancel": trigger35,
  "TR-shelf-create-save": trigger36,
  "TR-shelf-delete": trigger37,
  "TR-shelf-edit": trigger38,
  "TR-shelf-edit-cancel": trigger39,
  "TR-shelf-edit-save": trigger40,
};
