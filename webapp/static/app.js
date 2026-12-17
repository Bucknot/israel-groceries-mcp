(() => {
  "use strict";

  const STORAGE_KEY_LIST = "groceries_closed_list_v1";
  const PREF_LANG = "nanoclaw_lang";
  const PREF_THEME = "nanoclaw_theme";

  // =========================================================================
  // SHARED PREFERENCES (Portal :8443 Cookie + localStorage) & I18N
  // =========================================================================

  function getCookie(name) {
    const m = document.cookie.match(new RegExp(`(?:^|;\\s*)${name}=([^;]*)`));
    return m ? decodeURIComponent(m[1]) : null;
  }

  function setSharedPref(name, val) {
    try {
      document.cookie =
        `${name}=${encodeURIComponent(val)}; path=/; max-age=31536000; SameSite=Lax` +
        (location.protocol === "https:" ? "; Secure" : "");
    } catch {}
    try {
      localStorage.setItem(name, val);
    } catch {}
  }

  function getStoredPref(name) {
    const c = getCookie(name);
    if (c) return c;
    try {
      return localStorage.getItem(name);
    } catch {
      return null;
    }
  }

  function resolveInitialPrefs() {
    if (window.__NANOCLAW_INIT_PREFS__) {
      return {
        lang: window.__NANOCLAW_INIT_PREFS__.lang === "en" ? "en" : "he",
        theme: window.__NANOCLAW_INIT_PREFS__.theme === "light" ? "light" : "dark",
      };
    }
    const storedLang = getStoredPref(PREF_LANG);
    const storedTheme = getStoredPref(PREF_THEME);
    return {
      lang: storedLang === "en" ? "en" : "he",
      theme: storedTheme === "light" ? "light" : "dark",
    };
  }

  const I18N = {
    he: {
      docTitle: "השוואת סל קניות ומשלוח מיידי",
      brandTitle: "השוואת סל קניות",
      brandSubtitle: "סופרמרקטים בישראל, ירקות ופירות טריים ומשלוח מיידי בזמן אמת (Wolt, Yango Deli ואקספרס)",
      appsLink: "אפליקציות",
      appsLinkTitle: "חזרה לתפריט האפליקציות",
      langToggleLabel: "English",
      langToggleAria: "החלף שפה לאנגלית",
      themeToLight: "☀️ בהיר",
      themeToDark: "🌙 כהה",
      themeToggleAria: "החלף ערכת נושא",

      statCatalogLoading: "📦 טוען קטלוג ישראלי…",
      statCatalogSyncing: "📦 מסנכרן קטלוג ישראלי…",
      statCatalogReady: "📦 {k} מוצרים ({chains} רשתות)",
      statInstantDefault: "⚡ Wolt + Yango",
      statInstantLive: "⚡ {wolt} ב-Wolt{yango}",
      statInstantPlusYango: " + Yango",
      statChainsLoading: "טוען רשתות…",
      statChainsCount: "{n} רשתות",
      statAuthedLoading: "מחוברות: —",
      statAuthedCount: "מחוברות: {n}",

      mainSectionsAria: "מדורים ראשיים",
      tabBasket: "השוואת סל",
      tabInstant: "⚡ משלוח מיידי",
      tabSearch: "חיפוש מוצר",
      tabCarts: "עגלות חיות",
      tabMemory: "זיכרון והיסטוריה",
      tabChains: "רשתות והנחות",

      shoppingListLabel: "רשימת קניות",
      basketListEmptyCount: "(0 פריטים — בחרו מהקטלוג הישראלי הסגור)",
      basketListCount: "({total} {itemsWord} — {pkg} בסופר{prodPart})",
      basketListProdPart: " · {prod} ירקות ופירות",
      itemSingular: "פריט",
      itemPlural: "פריטים",
      instantListLabel: "⚡ רשימת קניות למשלוח מיידי",
      instantListEmptyCount: "(0 פריטים — מסונכרן עם הסל)",
      instantListCount: "({total} {itemsWord} — מסונכרן עם הסל)",

      btnBulkPaste: "📋 הדבקת רשימה",
      btnLoadSample: "טען רשימה לדוגמה",
      btnLoadLastCart: "טען עגלה אחרונה",
      btnJumpInstant: "⚡ השווה משלוח מיידי",
      btnClear: "נקה",
      clearSearchAria: "נקה חיפוש",
      catalogSuggestionsAria: "הצעות מקטלוג המוצרים הישראלי",
      basketCatalogPlaceholder: "הקלידו מוצר בעברית, באנגלית או ברקוד… למשל קוטג', חלב 3%, עגבניות, milk, 729…",
      instantCatalogPlaceholder: "חפשו בקטלוג הישראלי להוספת מוצרים… למשל חלב 3%, קוטג', אבוקדו, במבה…",

      comparisonEngineAria: "מנוע השוואה",
      modeResolve: "17 רשתות + פיצול ירקות",
      modeSupermcp: "מבצעי 32 רשתות (SuperMCP)",
      channelAria: "ערוץ קנייה",
      channelOnline: "אונליין",
      channelInStore: "בסניף",
      cityLabel: "עיר:",
      allowCheaperLabel: "אפשר מותגים זולים יותר",
      allowCheaperTooltip: "כשהאפשרות פעילה, הרשתות ישוו גם מותגים זולים יותר ומותגים פרטיים מאותו סוג וגודל. בטלו סימון כדי להשוות מותג/ברקוד מדויק בלבד.",
      splitProduceLabel: "פצל ירקות ופירות",
      applyClubDiscountsLabel: "החל הנחות מועדון",
      btnCompareBasket: "השווה סל",

      basketEmptyTitle: "השוו את כל רשימת הקניות בלחיצה אחת",
      basketEmptyDesc: "הוסיפו מוצרים למעלה כדי להשוות מחירים מנורמלים ליחידה, דמי משלוח, מבצעים פעילים והנחות מועדון בין רשתות השיווק וחנויות הירקות והפירות בישראל — או עברו ללשונית <strong>⚡ משלוח מיידי</strong> להשוואה בזמן אמת ב-Wolt ו-Yango Deli.",

      shoppingListEmptyHtml: "התחילו להקליד למעלה לחיפוש מתוך <strong>52,000+ מוצרי סופר בישראל</strong> (עברית, אנגלית או ברקוד), או לחצו על <strong>📋 הדבקת רשימה</strong> להתאמה אוטומטית.",
      freshProduceTag: "🌿 ירקות ופירות",
      freshProduceRange: "🌿 ירקות ופירות · {size}",
      chainsCountLabel: "{n} {word}",
      chainSingular: "רשת",
      chainPlural: "רשתות",
      lockExactBtn: "🔒 מדויק",
      lockAnyBtn: "🔓 כל מותג",
      lockExactTitle: "מותג/ברקוד מדויק בלבד. לחצו כדי לאפשר מותגים זולים/דומים למוצר זה.",
      lockAnyTitle: "מותרים מותגים זולים/דומים. לחצו לנעילה למותג/ברקוד המדויק.",
      decQtyAria: "הפחת כמות",
      incQtyAria: "הוסף כמות",
      removeItemTitle: "הסר פריט",
      removeItemAria: "הסר",

      acEmpty: "לא נמצאו מוצרים בקטלוג עבור \"{q}\". נסו שם בעברית, מוצר בסיסי באנגלית או ברקוד.",
      acSearchPill: "חיפוש ↵",
      acInListPill: "✓ ברשימה ({qty}) +1",
      acAddPill: "+ הוסף",
      toastUpdatedQty: "עודכן: {name} ({qty})",
      toastAddedItem: "נוסף: {name}",
      toastLoadedCatalog: "נטענו {n} פריטים מהקטלוג ({label})",
      toastMatchFailed: "לא ניתן להתאים את {label}: {err}",
      toastNoPastCart: "לא נמצאה היסטוריית עגלות קודמות",
      toastAddItemFirst: "הוסיפו לפחות מוצר אחד מהקטלוג הישראלי תחילה",
      toastPasteFirst: "הדביקו לפחות שורת מוצר אחת תחילה",
      toastBulkError: "שגיאה בהתאמת הרשימה: {err}",
      toastBulkAdded: "נוספו {n} {word} מהקטלוג הישראלי",
      labelSampleList: "רשימה לדוגמה",
      labelLastCart: "עגלה אחרונה מ-{chain}",
      labelQuickTopup: "השלמת קניות",
      labelLateNight: "לילה / שבת",
      labelFullBasket: "סל מלא",

      // Instant tab static & dynamic
      instantWoltDiscovering: "מאתר חנויות Wolt קרובות…",
      instantWoltDiscoveringCity: "מאתר חנויות Wolt באזור {city}…",
      instantWoltOpenStatus: "Wolt: {open}/{total} חנויות מכולת פתוחות באזור {city}",
      instantWoltUnavailable: "איתור חנויות Wolt אינו זמין",
      instantYangoChecking: "בודק זמינות Yango Deli…",
      instantYangoCheckingCity: "בודק זמינות Yango Deli באזור {city}…",
      instantYangoStatus: "Yango Deli: {state} · {eta} · מינימום {min}",
      instantYangoUnavailableCity: "Yango Deli: לא זמין באזור {city}",
      instantYangoUnavailable: "סטטוס Yango אינו זמין",
      instantDirectStrip: "אקספרס ישיר: טיב טעם · סופר יודה · נוי השדה",
      statusOpen: "פתוח",
      statusClosed: "סגור",
      statusFast: "מהיר",
      kmUnit: 'ק"מ',

      presetTopup: "⚡ השלמת קניות",
      presetWeekend: "🌙 לילה / שבת",
      presetFull: "🧺 סל מלא",
      areaLabel: "אזור:",
      btnUseLocation: "📍 המיקום שלי",
      btnLocating: "📍 מאתר מיקום…",
      btnGpsActive: "📍 GPS פעיל",
      geoTooltip: "שימוש ב-GPS של הדפדפן לטווח מדויק של Wolt ו-Yango Deli",
      geoUnsupported: "שירותי מיקום אינם נתמכים בדפדפן זה",
      geoError: "שגיאת מיקום: {err}",
      woltStoresLabel: "חנויות Wolt:",
      top5: "5 מובילות",
      top7: "7 מובילות",
      top10: "10 מובילות",
      btnCustomizeWolt: "בחירת חנויות Wolt",
      btnCustomizeWoltSelected: "בחירת חנויות Wolt ({n} נבחרו)",
      venuePickerTitle: "בחרו חנויות Wolt ספציפיות בסביבה",
      venuePickerHint: " — השאירו ללא סימון לבחירה אוטומטית של החנויות הפתוחות המובילות",
      btnAutoPick: "בחירה אוטומטית",
      btnRefreshNearby: "רענן חנויות קרובות",
      venuePickerEmpty: "לא נמצאו חנויות מכולת ב-Wolt במיקום זה.",
      toastResetAutoPick: "אופס לבחירה אוטומטית של חנויות Wolt פתוחות מובילות",
      toastVenueDiscoveryErr: "שגיאה באיתור חנויות: {err}",

      platformsLabel: "פלטפורמות:",
      platWoltMarket: "Wolt Market",
      platWoltChains: "סופרים ב-Wolt",
      platYangoDeli: "Yango Deli",
      platDirectExpress: "אקספרס ישיר",
      platGoodPharm: "Good Pharm",
      platScheduled: "השוואה למשלוח מתוזמן",
      sortInstantAria: "מיון תוצאות משלוח מיידי",
      sortValue: "הכי משתלם",
      sortFastest: "⚡ הכי מהיר",
      sortCoverage: "כיסוי סל",
      sortSubtotal: "מוצרים בלבד",
      woltPlusLabel: '<strong>Wolt+</strong> (משלוח <span class="ltr-iso" dir="ltr">₪0</span> מעל המינימום)',
      applyVouchersLabel: "החל שוברי מועדון",
      woltVoucherHint: "({club}: -{amount} ב-Wolt)",
      btnCompareInstant: "⚡ השווה משלוח מיידי",
      instantEmptyTitle: "השוו משלוחי מכולת מיידיים בזמן אמת",
      instantEmptyDesc: "השוואה חיה ראש-בראש בין <strong>Wolt Market</strong>, <strong>סופרמרקטים קרובים ב-Wolt</strong> (AM:PM, שופרסל, טיב טעם, רמי לוי בשכונה, סופר יודה, ויקטורי, קרפור, SPAR), <strong>Yango Deli</strong> ו<strong>אקספרס ישיר</strong> — כולל זמני הגעה, דמי משלוח לפי מרחק, חיסכון Wolt+, עמלת שירות 5%, מבצעים וקישורים ישירים להזמנה.",
      btnQuickDemo: "נסו דמו להשלמת קניות ⚡",

      // Search tab
      searchProductLabel: "שם המוצר",
      searchProductHint: "(הקלידו להצעות מיידיות מהקטלוג הישראלי)",
      searchQueryPlaceholder: "למשל חלב 3%, קוטג' תנובה, אבוקדו, קפה נמס…",
      searchBrandLabel: "מותג מועדף (אופציונלי)",
      searchBrandPlaceholder: "למשל תנובה",
      searchBarcodeLabel: "ברקוד (אופציונלי)",
      btnSearch: "חיפוש",
      searchCatSupermarket: "סופרים (10)",
      searchCatInstant: "⚡ מיידי (Wolt + Yango)",
      searchCatProduce: "ירקות ופירות (7)",
      searchCatAll: "כל 17 הרשתות",
      searchSortPrice: "הכי זול קודם",
      searchSortChain: "קבץ לפי חנות",
      searchEmptyTitle: "חיפוש חי ברשתות השיווק ובמשלוח המיידי",
      searchEmptyDesc: "חפשו כל מוצר מכולת או ירקות ופירות טריים ברשתות השיווק בישראל או בפלטפורמות המשלוח המיידי (Wolt + Yango Deli) במקביל, כולל מחיר מנורמל ליחידה וקישור ישיר למוצר.",
      loadingSearchInstant: "מחפש \"{q}\" בזמן אמת בחנויות Wolt, Yango Deli ואקספרס ({city})…",
      loadingSearchChains: "מחפש \"{q}\" ברשתות השיווק…",
      noInstantMatches: "לא נמצאו התאמות במשלוח מיידי עבור \"{q}\"",
      noProductMatches: "לא נמצאו מוצרים התואמים ל-\"{q}\"",
      instantSearchFoundHead: "⚡ נמצא ב-{venues} חנויות ({items} מוצרים) — {city}",
      searchMatchesCheapest: "{n} תוצאות (מהזול ליקר)",
      btnAddToList: "+ הוסף לרשימה",
      btnView: "צפה ↗",
      btnViewProduct: "צפה במוצר ↗",
      thStore: "חנות",
      thProduct: "מוצר",
      thEta: "זמן הגעה",
      thPrice: "מחיר",

      // Live Carts tab
      selectChainLabel: "בחרו רשת:",
      chainRamiLevy: "רמי לוי",
      chainShufersal: "שופרסל",
      chainTivTaam: "טיב טעם",
      chainWoltMarket: "Wolt Market",
      btnInspectCart: "בדוק עגלה חיה",
      btnClearCart: "רוקן עגלה",
      cartsEmptyTitle: "צפייה בעגלות החיות שלכם ברשתות",
      cartsEmptyDesc: "בחרו רשת מחוברת למעלה ולחצו על <strong>בדוק עגלה חיה</strong> כדי לצפות בפריטים ובסכום הביניים הנוכחי. לעולם לא מתבצע תשלום אוטומטי.",
      loadingLiveCart: "טוען עגלה חיה מ-{chain}…",
      cartEmptyOrExpired: "העגלה ב-{chain} ריקה או שפג תוקף ההתחברות",
      cartNoItemsReturned: "לא הוחזרו פריטים פעילים.",
      btnOpenChainCart: "פתח עגלה ב-{chain} ↗",
      liveCartTag: "עגלה חיה · {chain}",
      cartItemsCount: "{n} פריטים",
      cartSavings: "חיסכון: {amount}",
      cartTotalSub: "סה\"כ עגלה",
      btnOpenStoreCart: "פתח עגלה באתר ↗",
      thQty: "כמות",
      confirmClearCart: "לרוקן את העגלה החיה ב-{chain}?",
      toastCartCleared: "העגלה ב-{chain} רוקנה",
      cartClearedHeading: "העגלה ב-{chain} רוקנה",
      toastCartClearErr: "ריקון העגלה נכשל: {err}",

      // Memory & History tab
      memoryTitle: "זיכרון משק הבית והיסטוריית עגלות",
      memorySubtitle: "העדפות מוצרים שמורות, כללי תזונה והיסטוריית מילוי עגלות",
      btnRefresh: "רענן",
      savedPrefsTitle: "העדפות מוצרים שמורות",
      memorySearchPlaceholder: "סנן פריטים שמורים…",
      recentCartsTitle: "עגלות שמולאו לאחרונה",
      toastLoadMemoryErr: "טעינת הזיכרון נכשלה: {err}",
      btnReuseInBasket: "טען רשימה לסל",
      noCartHistory: "אין עדיין היסטוריית עגלות.",
      thQuery: "מוצר",
      thPrefBrand: "מותג מועדף",
      thMappedChains: "רשתות משויכות",
      thUses: "שימושים",
      noMatchingSavedItems: "אין פריטים שמורים תואמים.",

      // Chains & Discounts tab
      chainsTitle: "רשתות מחוברות והנחות מועדון",
      chainsSubtitle: "סטטוס חיבור חי, פרטי סניף ושוברי מועדון שמורים מ-fid-mcp",
      btnRefreshCatalog: "רענן קטלוג ישראלי",
      btnSyncingFeeds: "מסנכרן 8 מקורות…",
      btnRefreshStatus: "רענן סטטוס",
      btnRefreshDiscounts: "רענן הנחות מועדון",
      btnRefreshing: "מרענן…",
      toastCatalogRefreshed: "הקטלוג רוענן: {total} מוצרים ({chains} רשתות, {sec} שנ')",
      toastCatalogRefreshErr: "רענון הקטלוג נכשל: {err}",
      toastDiscountsRefreshed: "הנחות המועדון רועננו מ-fid-mcp",
      toastLoadChainsErr: "טעינת הרשתות נכשלה: {err}",
      chainsGroupSupermarkets: "סופרמרקטים",
      chainsGroupProduce: "ירקות ופירות טריים",
      badgeAuthenticated: "מחובר",
      badgeCatalogOnly: "קטלוג בלבד",
      badgeApiCart: "עגלת API",
      badgeApiCartReady: "עגלת API מוכנה",
      badgeBrowserHandoff: "מעבר לאתר",
      badgeBarcode: "ברקוד",

      // Modals
      safeModeBadge: "מצב בטוח — לעולם לא מבצע תשלום",
      fillCartDefaultTitle: "מילוי עגלה",
      closeAria: "סגור",
      btnClose: "סגור",
      btnCancel: "ביטול",
      bulkModalBadge: "התאמה אוטומטית לקטלוג הישראלי הסגור",
      bulkModalTitle: "📋 הדבקת רשימת קניות",
      bulkInstructions: "הדביקו את רשימת הקניות שלכם (מוצר אחד בכל שורה — בעברית או באנגלית, עם כמויות כמו <code>x2</code> או <code>1 ק&quot;ג</code>). כל שורה תותאם למוצרים אמיתיים מהקטלוג הישראלי כדי שתוכלו לעבור ולהחליף לפני ההוספה.",
      bulkReplaceLabel: "החלף את רשימת הקניות הנוכחית",
      btnBulkMatch: "התאם שורות לקטלוג הישראלי ←",
      btnBulkMatching: "מתאים…",
      btnBulkBack: "→ ערוך טקסט שהודבק",
      btnBulkConfirm: "הוסף פריטים מותאמים לרשימה",
      btnBulkConfirmCount: "הוסף {n} {word} לרשימה",
      bulkReviewSummary: "הותאמו {matched} מתוך {total} שורות למוצרים אמיתיים מהקטלוג הישראלי — לחצו על כל אפשרות למטה כדי להחליף התאמה.",
      bulkConfNone: "ללא התאמה",
      bulkConfHigh: "התאמה גבוהה",
      bulkConfMed: "התאמה טובה",
      bulkConfVerify: "בדקו התאמה",
      bulkPastedLabel: "הודבק:",
      bulkNotFound: "← לא נמצא בקטלוג הישראלי (דלגו או חפשו ידנית)",
      bulkPickLabel: "בחרו:",

      // Basket & SuperMCP comparison
      loadingSupermcp: "משווה {n} מוצרים ב-32 סופרמרקטים דרך SuperMCP…",
      loadingResolve: "משווה {n} מוצרים ב-17 רשתות שיווק בישראל…",
      loadingInstant: "משווה {n} מוצרים בזמן אמת ב-Wolt{yango}{direct} באזור {city}…",
      loadingInstantYango: ", Yango Deli",
      loadingInstantDirect: " ואקספרס ישיר",
      errorHeading: "שגיאה",
      dietaryAlert: "התראת תזונה:",
      tipLabel: "טיפ:",
      skippedLabel: "נדלגו ({n}):",
      restoreItemTitle: "שחזר פריט",
      btnRestoreAll: "שחזר הכל",
      sectionSupermarket: "סל סופרמרקט",
      sectionProduce: "סל ירקות ופירות",
      sectionSingle: "השוואת סל",
      noChainMatches: "לא נמצאו התאמות ברשתות.",

      heroCompleteBelowMin: "⚠ {title} מלא · מתחת למינימום {min}",
      heroBestComplete: "★ {title} המשתלם ביותר (מלא)",
      heroBestAvailable: "⚠ הטוב ביותר הזמין — {title} ({matched}/{total} · חסרים {missing})",
      missingLabel: "חסר:",
      btnSwapInline: "⇄ החלף: {name} ({price})",
      btnSkip: "דלג",
      btnSkipX: "✕ דלג",
      skipTooltip: "הסר זמנית מוצר זה מההשוואה",
      skipInstantTooltip: "הסר זמנית מוצר זה ודרג מחדש את החנויות",
      netEffectiveTotal: "סה\"כ אפקטיבי נטו",
      swapsCountNote: " · {n} החלפות",
      partialItemsOnly: "{matched}/{total} פריטים בלבד · הערכה ~{est} לסל מלא",
      partialItemsOnlyShort: "{matched}/{total} פריטים בלבד",
      estFullNote: "הערכה ~{est} למלא",
      badgeMatched: "{matched}/{total} נמצאו{swapped}",
      badgeSwappedSuffix: " ({n} הוחלפו)",
      badgeSubtotal: "ביניים {amount}",
      badgeDelivery: "משלוח {amount}",
      freeLabel: "חינם",
      badgeBelowMinGap: "מתחת למינימום {min} (חסר +{gap})",
      badgeClubDisc: "מועדון -{amount}{club}",
      btnFillChainCart: "מלא עגלה ב-{name} ({n} פריטים)",
      btnFillCart: "מלא עגלה",

      worthKnowing: "שווה לדעת:",
      cheaperBy: "זול בכ-{diff}",
      ifAcceptSwaps: "אם תאשרו {n} החלפות מותג עבור {names}",
      ifSkipItems: "אם תדלגו על {names}",
      btnAcceptSwapsFor: "✓ אשר {n} החלפות ב-{name}",
      btnAcceptSwaps: "✓ אשר {n} החלפות",
      btnInspectStore: "בדוק חנות",

      allFoundCheck: "כל {n} נמצאו ✓{swapped}",
      allFoundSimple: "הכל נמצא ✓",
      swappedShort: " ({n} הוחלפו)",
      badgeAuthed: "מחובר",
      btnSwapsAvail: "⇄ {n} תחליפים",
      badgeMinShort: "מינימום {min}",
      badgeMinGapShort: "מינימום {min} (+{gap})",
      chainRankingTitle: "{title} — דירוג רשתות ({n} פריטים פעילים)",
      thChain: "רשת",
      thCoverage: "כיסוי",
      thSubtotal: "סכום ביניים",
      thDelivery: "משלוח",
      thClubDiscount: "הנחת מועדון",
      thTotal: "סה\"כ",
      thAction: "פעולה",
      dividerCompleteChains: "✓ סל מלא — כל {items} הפריטים ({stores} רשתות)",
      dividerPartialChains: "⚠ התאמה חלקית — חסרים פריטים ({stores} רשתות)",
      itemBreakdownTitle: "{title} — פירוט מוצרים ({n} רשתות מובילות)",
      thItem: "מוצר",
      inStockAt: "במלאי ב: {chains}",
      notFoundAnyChain: "לא נמצא באף רשת",
      missingCell: "✕ חסר",
      similarInStock: "דומה במלאי:",
      btnUse: "✓ בחר",
      badgeSwap: "⇄ הוחלף",
      badgeMem: "זיכרון",
      btnUndoSwap: "בטל החלפה",
      btnUndo: "בטל",

      noSupermcpTitle: "לא הוחזרו תוצאות מ-SuperMCP",
      noSupermcpDesc: "נסו את מצב ההשוואה הישיר ל-17 רשתות.",
      supermcpHeroComplete: "★ החנות המשתלמת ביותר (סל מלא · 32 רשתות)",
      supermcpHeroPartial: "⚠ הטוב ביותר הזמין ({priced}/{req} · חסרים {miss})",
      deliveredLabel: "כולל משלוח",
      afterClubSuffix: " (לאחר הנחת מועדון)",
      badgePromos: "{n} מבצעים{save}",
      btnOpenStoreNamed: "פתח {name} ↗",
      thItemsSubtotal: "סכום מוצרים",
      thNetDelivered: "סה\"כ כולל משלוח",
      thMissing: "חסרים",
      missingShortCount: "חסרים {n}",
      dividerCompleteStores: "✓ סל מלא — כל {items} הפריטים ({stores} חנויות)",
      dividerPartialStores: "⚠ התאמה חלקית — חסרים פריטים ({stores} חנויות)",

      // Fill modal & Instant handoff
      toastNoMatchedToFill: "אין פריטים מותאמים למילוי ברשת זו",
      fillingCartTitle: "ממלא עגלה ב-{name} ({n} פריטים)…",
      fillingStoreTitle: "ממלא עגלה ב-{name}…",
      syncingToStore: "מסנכרן {n} פריטים ל-{chain}…",
      cartSynced: "העגלה סונכרנה ✓",
      browserHandoffReady: "מוכן למעבר לאתר",
      badgeMode: "מצב: {mode}",
      badgeFailedCount: "{n} נכשלו",
      thStatus: "סטטוס",
      toastCartPrepared: "העגלה הוכנה עבור {name}",
      cartFillErrorTitle: "שגיאה במילוי העגלה",
      handoffDirectBadge: "{platform} · קישורים ישירים למוצרים (מצב בטוח)",
      badgeItems: "מוצרים {amount}",
      badgeService: "שירות {amount}",
      badgeSmallOrder: "הזמנה קטנה {amount}",
      badgeTotalStrong: "סה\"כ {amount}",
      missingBanner: "חסרים ({n}):",
      thDone: "בוצע",
      thProductClick: "מוצר (לחצו לפתיחה באפליקציה/אתר)",
      thLineTotal: "סה\"כ לשורה",
      replacedFor: "הוחלף עבור:",
      forQuery: "עבור:",
      btnCopyList: "העתק רשימה",
      btnOpenPlatformStore: "פתח חנות {platform} ↗",
      toastChecklistCopied: "רשימת ההזמנה עם הקישורים הועתקה!",
      toastClipboardErr: "לא ניתן לגשת ללוח ההעתקה",

      // Instant comparison view
      noInstantVenuesTitle: "לא נמצאו חנויות משלוח מיידי",
      instantHeroComplete: "★ הסל המלא המשתלם ביותר",
      instantHeroCompleteMin: "★ סל מלא משתלם · הוסיפו {gap} למינימום",
      instantHeroPartial: "⚠ הטוב ביותר הזמין ({matched}/{total} · חסרים {missing})",
      badgeFoundCount: "{matched}/{total} נמצאו{swapped}",
      btnOrderChecklist: "רשימת הזמנה",
      btnOpenShort: "פתח ↗",
      btnOpenStoreExt: "פתח חנות ↗",
      noteFastest: "⚡ הכי מהיר{complete}: <strong dir=\"auto\">{name}</strong> ({eta}, {price})",
      noteCompleteWord: " (סל מלא)",
      noteYangoBeatsWolt: "⚔️ <strong>Yango Deli</strong> זול יותר מהחנות המשתלמת ב-Wolt ב-<strong>{diff}</strong>",
      noteWoltBeatsYango: "⚔️ <strong>Wolt</strong> ({name}) זול יותר מ-Yango Deli ב-<strong>{diff}</strong>",
      noteWoltBetterCov: "⚔️ <strong>Wolt</strong> ({name}) עם כיסוי טוב יותר ({wolt}/{total} מול Yango {yango}/{total})",
      noteYangoBetterCov: "⚔️ <strong>Yango Deli</strong> עם כיסוי טוב יותר ({yango}/{total} מול Wolt {wolt}/{total})",
      noteBenchSaves: "חוסך {amount}",
      noteBenchPremium: "+{amount} לעומת משלוח מתוזמן",
      noteBenchmark: "📊 מול {name} ({price}): <strong>{diff}</strong>",
      inspectStoreAria: "בדוק מוצרי חנות",
      similarTooltip: "מוצרים דומים במלאי",
      cibusBadge: "סיבוס",
      badgeSmallOrderFee: "עמלת הזמנה קטנה (+{fee})",
      badgeFoundPanel: "✓ {n} נמצאו{replaced}",
      badgeReplacedSuffix: " ({n} הוחלפו)",
      badgeSimilarAvail: "⇄ {n} דומים במלאי",
      badgeOutOfStock: "✕ {n} חסרים במלאי",
      badgeAllMatched: "כל {n} הפריטים נמצאו",
      missingPanelHead: "✕ חסרים / אזלו במלאי כאן ({n}) — בחרו תחליף דומה או דלגו:",
      btnAutoReplaceAll: "✓ החלף אוטומטית את כל {n} בתחליף המוביל",
      exactInStockAt: "המוצר המדויק במלאי ב: {stores}",
      exactOutEverywhere: "המוצר המדויק חסר בכל החנויות שהושוו",
      badgeBottleneck: "צוואר בקבוק",
      btnCloseSearch: "סגור חיפוש",
      btnSearchStore: "🔍 חפש בחנות",
      searchStoreTooltip: "חפשו בזמן אמת בחנות זו תחליף אחר",
      similarAtStore: "⇄ מוצרים דומים במלאי ב-{store}:",
      btnReplace: "✓ החלף",
      searchStorePlaceholder: "חיפוש ב-{store}…",
      searchingStore: "מחפש ב-{store}…",
      noStoreSearchMatches: "לא נמצאו מוצרים תואמים בחנות זו — נסו מילה קצרה יותר בעברית.",
      lowestPriceTag: "★ המחיר הזול ביותר",
      badgeReplaced: "הוחלף",
      noItemsMatchedStore: "לא נמצאו פריטים תואמים בחנות זו.",
      footItems: "מוצרים",
      footCheckout: "לתשלום",
      allStoresTitle: "כל החנויות ({n})",
      allStoresHint: " — לחצו על כל חנות לבדיקת פריטים ותחליפים למעלה",
      thFees: "עמלות ומשלוח",
      detailsSummary: "פרטים נוספים: טבלת השוואת מחירים{markup}",
      detailsMarkupSuffix: " ופער מחירים Wolt מול ישיר",
      woltVsDirectTitle: "Wolt מול ישיר: {brand}",
      markupMeta: "({n} מוצרים משותפים · פער מחיר {pct})",

      // Compact fees
      feeWoltPlus: "₪0 (W+)",
      feeFreeDeliv: "משלוח חינם",
      feeDeliv: "{amount} משלוח",
      feeSvc: "+{amount} שירות",
      feeMin: "+{amount} מינימום",
      feeClub: "-{amount} מועדון",

      // Units, modes, statuses
      unit_unit: "יח'",
      unit_kg: 'ק"ג',
      unit_100g: "100 גרם",
      unit_100ml: '100 מ"ל',
      unit_l: "ליטר",
      unit_liter: "ליטר",
      mode_replace: "החלפה",
      mode_merge: "מיזוג",
      status_added: "נוסף",
      status_planned: "מתוכנן",
      status_failed: "נכשל",
      status_skipped: "נדלג",
      platLabel_direct: "אקספרס ישיר",
      estPrefix: "הערכה",
    },

    en: {
      docTitle: "Groceries — Basket Compare & Instant Delivery",
      brandTitle: "Groceries",
      brandSubtitle: "Multi-chain Israeli supermarkets, fresh produce & live instant delivery (Wolt, Yango Deli & Express)",
      appsLink: "Apps",
      appsLinkTitle: "Back to Apps Selection Menu",
      langToggleLabel: "עברית",
      langToggleAria: "Switch language to Hebrew",
      themeToLight: "☀️ Light",
      themeToDark: "🌙 Dark",
      themeToggleAria: "Toggle theme",

      statCatalogLoading: "📦 Loading IL catalog…",
      statCatalogSyncing: "📦 Syncing IL catalog…",
      statCatalogReady: "📦 {k} IL items ({chains}ch)",
      statInstantDefault: "⚡ Wolt + Yango",
      statInstantLive: "⚡ {wolt} Wolt{yango}",
      statInstantPlusYango: " + Yango",
      statChainsLoading: "Loading chains…",
      statChainsCount: "{n} chains",
      statAuthedLoading: "Authed: —",
      statAuthedCount: "Authed: {n}",

      mainSectionsAria: "Main sections",
      tabBasket: "Basket",
      tabInstant: "⚡ Instant",
      tabSearch: "Search",
      tabCarts: "Live Carts",
      tabMemory: "Memory",
      tabChains: "Chains",

      shoppingListLabel: "Shopping List",
      basketListEmptyCount: "(0 items — pick from closed Israeli catalog)",
      basketListCount: "({total} {itemsWord} — {pkg} supermarket{prodPart})",
      basketListProdPart: " · {prod} fresh produce",
      itemSingular: "item",
      itemPlural: "items",
      instantListLabel: "⚡ Instant Delivery Shopping List",
      instantListEmptyCount: "(0 items — synced with Basket)",
      instantListCount: "({total} {itemsWord} — synced with Basket)",

      btnBulkPaste: "📋 Bulk Paste",
      btnLoadSample: "Load sample list",
      btnLoadLastCart: "Load last cart",
      btnJumpInstant: "⚡ Compare Instant",
      btnClear: "Clear",
      clearSearchAria: "Clear search",
      catalogSuggestionsAria: "Israeli grocery catalog suggestions",
      basketCatalogPlaceholder: "Type a product in Hebrew, English, or barcode… e.g. קוטג', חלב 3%, עגבניות, milk, 729…",
      instantCatalogPlaceholder: "Search Israeli catalog to add items… e.g. חלב 3%, קוטג', אבוקדו, במבה…",

      comparisonEngineAria: "Comparison engine",
      modeResolve: "17-Chain + Produce Split",
      modeSupermcp: "SuperMCP 32-Chain Promos",
      channelAria: "Channel",
      channelOnline: "Online",
      channelInStore: "In-Store",
      cityLabel: "City:",
      allowCheaperLabel: "Allow different cheaper brands",
      allowCheaperTooltip: "When enabled, chains compare cheaper brands & store labels of the same product type/size. Uncheck to match the exact selected brand/barcode only.",
      splitProduceLabel: "Split fresh produce",
      applyClubDiscountsLabel: "Apply club discounts",
      btnCompareBasket: "Compare Basket",

      basketEmptyTitle: "Compare your full grocery list in one shot",
      basketEmptyDesc: "Add items above to compare unit-normalized prices, delivery fees, active promotions, and your club discounts across Israeli supermarkets and specialty fresh produce stores — or switch to <strong>⚡ Instant</strong> for live 15–45 min delivery comparison across Wolt &amp; Yango Deli.",

      shoppingListEmptyHtml: "Start typing above to search <strong>52,000+ real Israeli grocery products</strong> (Hebrew, English, or barcode), or click <strong>📋 Bulk Paste</strong> to auto-match a text list.",
      freshProduceTag: "🌿 Fresh Produce",
      freshProduceRange: "🌿 Fresh produce · {size}",
      chainsCountLabel: "{n} {word}",
      chainSingular: "chain",
      chainPlural: "chains",
      lockExactBtn: "🔒 Exact",
      lockAnyBtn: "🔓 Any brand",
      lockExactTitle: "Exact brand/barcode only. Tap to allow cheaper/similar brands for this item.",
      lockAnyTitle: "Any cheaper/similar brand allowed. Tap to lock to exact brand/barcode.",
      decQtyAria: "Decrease quantity",
      incQtyAria: "Increase quantity",
      removeItemTitle: "Remove item",
      removeItemAria: "Remove",

      acEmpty: "No catalog items found for \"{q}\". Try Hebrew name, English staple, or barcode.",
      acSearchPill: "Search ↵",
      acInListPill: "✓ In list ({qty}) +1",
      acAddPill: "+ Add",
      toastUpdatedQty: "Updated {name} ({qty})",
      toastAddedItem: "Added: {name}",
      toastLoadedCatalog: "Loaded {n} catalog items ({label})",
      toastMatchFailed: "Could not match {label}: {err}",
      toastNoPastCart: "No past cart history found",
      toastAddItemFirst: "Add at least one item from the Israeli catalog first",
      toastPasteFirst: "Paste at least one grocery line first",
      toastBulkError: "Bulk match error: {err}",
      toastBulkAdded: "Added {n} {word} from Israeli catalog",
      labelSampleList: "sample list",
      labelLastCart: "last {chain} cart",
      labelQuickTopup: "Quick Top-Up",
      labelLateNight: "Late Night",
      labelFullBasket: "Full Basket",

      // Instant tab
      instantWoltDiscovering: "Discovering nearby Wolt stores…",
      instantWoltDiscoveringCity: "Discovering Wolt stores in {city}…",
      instantWoltOpenStatus: "Wolt: {open}/{total} grocery stores open in {city}",
      instantWoltUnavailable: "Wolt discovery unavailable",
      instantYangoChecking: "Checking Yango Deli depot…",
      instantYangoCheckingCity: "Checking Yango Deli in {city}…",
      instantYangoStatus: "Yango Deli: {state} · {eta} · Min {min}",
      instantYangoUnavailableCity: "Yango Deli: Unavailable in {city}",
      instantYangoUnavailable: "Yango status unavailable",
      instantDirectStrip: "Direct Express: Tiv Taam · Super Yuda · Noy HaSade",
      statusOpen: "Open",
      statusClosed: "Closed",
      statusFast: "Fast",
      kmUnit: "km",

      presetTopup: "⚡ Quick Top-Up",
      presetWeekend: "🌙 Late Night / Shabbat",
      presetFull: "🧺 Full Basket",
      areaLabel: "Area:",
      btnUseLocation: "📍 Use My Location",
      btnLocating: "📍 Locating…",
      btnGpsActive: "📍 GPS Active",
      geoTooltip: "Use browser GPS for exact Wolt & Yango Deli radius",
      geoUnsupported: "Geolocation is not supported in this browser",
      geoError: "Location error: {err}",
      woltStoresLabel: "Wolt stores:",
      top5: "Top 5",
      top7: "Top 7",
      top10: "Top 10",
      btnCustomizeWolt: "Customize Wolt Stores",
      btnCustomizeWoltSelected: "Customize Wolt Stores ({n} selected)",
      venuePickerTitle: "Select specific Wolt stores nearby",
      venuePickerHint: " — leave all unchecked to auto-pick the top open chains",
      btnAutoPick: "Auto-Pick Top",
      btnRefreshNearby: "Refresh Nearby",
      venuePickerEmpty: "No Wolt grocery stores discovered for this location.",
      toastResetAutoPick: "Reset to auto-pick top open Wolt stores",
      toastVenueDiscoveryErr: "Venue discovery error: {err}",

      platformsLabel: "Platforms:",
      platWoltMarket: "Wolt Market",
      platWoltChains: "Wolt Supermarkets",
      platYangoDeli: "Yango Deli",
      platDirectExpress: "Direct Express",
      platGoodPharm: "Good Pharm",
      platScheduled: "Scheduled Benchmark",
      sortInstantAria: "Sort instant results",
      sortValue: "Best Total",
      sortFastest: "⚡ Fastest",
      sortCoverage: "Coverage",
      sortSubtotal: "Items Only",
      woltPlusLabel: '<strong>Wolt+</strong> (<span class="ltr-iso" dir="ltr">₪0</span> delivery over min)',
      applyVouchersLabel: "Apply club vouchers",
      woltVoucherHint: "({club}: -{amount} Wolt)",
      btnCompareInstant: "⚡ Compare Instant Delivery",
      instantEmptyTitle: "Compare Instant Grocery Delivery in Real Time",
      instantEmptyDesc: "Head-to-head live comparison across <strong>Wolt Market</strong>, nearby <strong>Wolt supermarkets</strong> (AM:PM, Shufersal, Tiv Taam, Rami Levy BaShchuna, Super Yuda, Victory, Carrefour, SPAR), <strong>Yango Deli</strong>, and <strong>Direct Express</strong> — with live ETAs, distance-based delivery fees, Wolt+ savings, 5% service fees, item promos, and direct checkout links.",
      btnQuickDemo: "Try Quick Top-Up Demo ⚡",

      // Search tab
      searchProductLabel: "Product name",
      searchProductHint: "(type for instant Israeli catalog suggestions)",
      searchQueryPlaceholder: "e.g. חלב 3%, קוטג' תנובה, אבוקדו, קפה נמס…",
      searchBrandLabel: "Preferred Brand (optional)",
      searchBrandPlaceholder: "e.g. תנובה",
      searchBarcodeLabel: "Barcode (optional)",
      btnSearch: "Search",
      searchCatSupermarket: "Supermarkets (10)",
      searchCatInstant: "⚡ Instant (Wolt + Yango)",
      searchCatProduce: "Fresh Produce (7)",
      searchCatAll: "All 17 Chains",
      searchSortPrice: "Cheapest First",
      searchSortChain: "Group by Store",
      searchEmptyTitle: "Live multi-chain & instant catalog search",
      searchEmptyDesc: "Search any grocery or fresh produce item across Israeli supermarkets or instant delivery platforms (Wolt venues + Yango Deli) in parallel with normalized unit prices and direct product links.",
      loadingSearchInstant: "Searching \"{q}\" live across Wolt stores, Yango Deli & Express ({city})…",
      loadingSearchChains: "Searching \"{q}\" across chains…",
      noInstantMatches: "No instant delivery matches for \"{q}\"",
      noProductMatches: "No products matched \"{q}\"",
      instantSearchFoundHead: "⚡ Found in {venues} stores ({items} items) — {city}",
      searchMatchesCheapest: "{n} Matches (Cheapest First)",
      btnAddToList: "+ Add to List",
      btnView: "View ↗",
      btnViewProduct: "View Product ↗",
      thStore: "Store",
      thProduct: "Product",
      thEta: "ETA",
      thPrice: "Price",

      // Live Carts tab
      selectChainLabel: "Select chain:",
      chainRamiLevy: "Rami Levy",
      chainShufersal: "Shufersal",
      chainTivTaam: "Tiv Taam",
      chainWoltMarket: "Wolt Market",
      btnInspectCart: "Inspect Live Cart",
      btnClearCart: "Clear Cart",
      cartsEmptyTitle: "Inspect your live supermarket carts",
      cartsEmptyDesc: "Select an authenticated chain above and click <strong>Inspect Live Cart</strong> to view its current items and subtotal. Payment is never submitted automatically.",
      loadingLiveCart: "Fetching live cart from {chain}…",
      cartEmptyOrExpired: "{chain} cart is empty or session expired",
      cartNoItemsReturned: "No active items returned.",
      btnOpenChainCart: "Open {chain} Cart ↗",
      liveCartTag: "Live Cart · {chain}",
      cartItemsCount: "{n} items",
      cartSavings: "Savings: {amount}",
      cartTotalSub: "Cart total",
      btnOpenStoreCart: "Open Store Cart ↗",
      thQty: "Qty",
      confirmClearCart: "Clear the live cart on {chain}?",
      toastCartCleared: "Cleared {chain} cart",
      cartClearedHeading: "Cleared {chain} cart",
      toastCartClearErr: "Failed to clear cart: {err}",

      // Memory & History tab
      memoryTitle: "Household Memory & Past Carts",
      memorySubtitle: "Saved SKU preferences, dietary rules, and cart fill history",
      btnRefresh: "Refresh",
      savedPrefsTitle: "Saved Product Preferences",
      memorySearchPlaceholder: "Filter saved items…",
      recentCartsTitle: "Recent Filled Carts",
      toastLoadMemoryErr: "Could not load memory: {err}",
      btnReuseInBasket: "Reuse List in Basket",
      noCartHistory: "No cart history yet.",
      thQuery: "Query",
      thPrefBrand: "Preferred Brand",
      thMappedChains: "Mapped Chains",
      thUses: "Uses",
      noMatchingSavedItems: "No matching saved items.",

      // Chains & Discounts tab
      chainsTitle: "Connected Chains & Club Discounts",
      chainsSubtitle: "Live auth status, branch context, and cached fid-mcp vouchers",
      btnRefreshCatalog: "Refresh IL Catalog",
      btnSyncingFeeds: "Syncing 8 Feeds…",
      btnRefreshStatus: "Refresh Status",
      btnRefreshDiscounts: "Refresh Club Discounts",
      btnRefreshing: "Refreshing…",
      toastCatalogRefreshed: "Catalog refreshed: {total} IL products ({chains} chains, {sec}s)",
      toastCatalogRefreshErr: "Catalog refresh failed: {err}",
      toastDiscountsRefreshed: "Club discounts refreshed from fid-mcp",
      toastLoadChainsErr: "Could not load chains: {err}",
      chainsGroupSupermarkets: "Supermarkets",
      chainsGroupProduce: "Specialty Fresh Produce",
      badgeAuthenticated: "Authenticated",
      badgeCatalogOnly: "Catalog Only",
      badgeApiCart: "API Cart",
      badgeApiCartReady: "API Cart Ready",
      badgeBrowserHandoff: "Browser Handoff",
      badgeBarcode: "Barcode",

      // Modals
      safeModeBadge: "Safe Mode — Never Submits Payment",
      fillCartDefaultTitle: "Fill Cart",
      closeAria: "Close",
      btnClose: "Close",
      btnCancel: "Cancel",
      bulkModalBadge: "Closed Israeli Catalog Auto-Match",
      bulkModalTitle: "📋 Bulk Paste Shopping List",
      bulkInstructions: "Paste your grocery list (one item per line — Hebrew or English, quantities like <code>x2</code> or <code>1 ק&quot;ג</code>). Each line will be matched to real Israeli catalog items so you can review and swap before adding.",
      bulkReplaceLabel: "Replace current shopping list",
      btnBulkMatch: "Match Lines to Israeli Catalog →",
      btnBulkMatching: "Matching…",
      btnBulkBack: "← Edit Pasted Text",
      btnBulkConfirm: "Add Matched Items to List",
      btnBulkConfirmCount: "Add {n} Matched {word} to List",
      bulkReviewSummary: "Matched {matched} of {total} pasted lines to real Israeli catalog items — click any chip below to swap a match.",
      bulkConfNone: "No match",
      bulkConfHigh: "High match",
      bulkConfMed: "Good match",
      bulkConfVerify: "Verify match",
      bulkPastedLabel: "Pasted:",
      bulkNotFound: "→ Not found in Israeli catalog (skip or search manually)",
      bulkPickLabel: "Pick:",

      // Basket & SuperMCP comparison
      loadingSupermcp: "Comparing {n} catalog items across 32 supermarkets via SuperMCP…",
      loadingResolve: "Resolving {n} catalog items across 17 Israeli chains…",
      loadingInstant: "Comparing {n} catalog items live across Wolt{yango}{direct} in {city}…",
      loadingInstantYango: ", Yango Deli",
      loadingInstantDirect: " & Direct Express",
      errorHeading: "Error",
      dietaryAlert: "Dietary Alert:",
      tipLabel: "Tip:",
      skippedLabel: "Skipped ({n}):",
      restoreItemTitle: "Restore item",
      btnRestoreAll: "Restore all",
      sectionSupermarket: "Supermarket Basket",
      sectionProduce: "Fresh Produce Basket",
      sectionSingle: "Basket Comparison",
      noChainMatches: "No chain matches found.",

      heroCompleteBelowMin: "⚠ Complete {title} · Below Min {min}",
      heroBestComplete: "★ Best Complete {title}",
      heroBestAvailable: "⚠ Best Available {title} ({matched}/{total} · {missing} missing)",
      missingLabel: "Missing:",
      btnSwapInline: "⇄ Swap: {name} ({price})",
      btnSkip: "Skip",
      btnSkipX: "✕ Skip",
      skipTooltip: "Temporarily exclude this item from comparison",
      skipInstantTooltip: "Temporarily exclude this item and re-rank stores",
      netEffectiveTotal: "Net effective total",
      swapsCountNote: " · {n} swap(s)",
      partialItemsOnly: "{matched}/{total} items only · est. ~{est} full",
      partialItemsOnlyShort: "{matched}/{total} items only",
      estFullNote: "est. ~{est} full",
      badgeMatched: "{matched}/{total} matched{swapped}",
      badgeSwappedSuffix: " ({n} swapped)",
      badgeSubtotal: "Subtotal {amount}",
      badgeDelivery: "Delivery {amount}",
      freeLabel: "FREE",
      badgeBelowMinGap: "Below min {min} (+{gap} needed)",
      badgeClubDisc: "Club -{amount}{club}",
      btnFillChainCart: "Fill {name} Cart ({n} items)",
      btnFillCart: "Fill Cart",

      worthKnowing: "Worth knowing:",
      cheaperBy: "~{diff} cheaper",
      ifAcceptSwaps: "if you accept {n} brand swap(s) for {names}",
      ifSkipItems: "if you skip {names}",
      btnAcceptSwapsFor: "✓ Accept {n} swap(s) for {name}",
      btnAcceptSwaps: "✓ Accept {n} swap(s)",
      btnInspectStore: "Inspect store",

      allFoundCheck: "All {n} found ✓{swapped}",
      allFoundSimple: "All found ✓",
      swappedShort: " ({n} swap)",
      badgeAuthed: "Authed",
      btnSwapsAvail: "⇄ {n} swap(s) avail",
      badgeMinShort: "Min {min}",
      badgeMinGapShort: "Min {min} (+{gap})",
      chainRankingTitle: "{title} — Chain Ranking ({n} active items)",
      thChain: "Chain",
      thCoverage: "Coverage",
      thSubtotal: "Subtotal",
      thDelivery: "Delivery",
      thClubDiscount: "Club Discount",
      thTotal: "Total",
      thAction: "Action",
      dividerCompleteChains: "✓ Complete Basket — All {items} items ({stores} chains)",
      dividerPartialChains: "⚠ Partial Matches — Missing items ({stores} chains)",
      itemBreakdownTitle: "{title} — Item Breakdown (Top {n} Chains)",
      thItem: "Item",
      inStockAt: "In stock: {chains}",
      notFoundAnyChain: "Not found in any chain",
      missingCell: "✕ Missing",
      similarInStock: "Similar in stock:",
      btnUse: "✓ Use",
      badgeSwap: "⇄ Swap",
      badgeMem: "mem",
      btnUndoSwap: "Undo swap",
      btnUndo: "Undo",

      noSupermcpTitle: "No SuperMCP plans returned",
      noSupermcpDesc: "Try the 17-Chain direct comparison mode.",
      supermcpHeroComplete: "★ Best Complete Store (32-Chain Promo Compare)",
      supermcpHeroPartial: "⚠ Best Available ({priced}/{req} · {miss} missing)",
      deliveredLabel: "Delivered",
      afterClubSuffix: " (after club discount)",
      badgePromos: "{n} promo(s){save}",
      btnOpenStoreNamed: "Open {name} ↗",
      thItemsSubtotal: "Items Subtotal",
      thNetDelivered: "Net Delivered",
      thMissing: "Missing",
      missingShortCount: "-{n} missing",
      dividerCompleteStores: "✓ Complete Basket — All {items} items ({stores} stores)",
      dividerPartialStores: "⚠ Partial Matches — Missing items ({stores} stores)",

      // Fill modal & Instant handoff
      toastNoMatchedToFill: "No matched items to fill for this chain",
      fillingCartTitle: "Filling {name} cart ({n} items)…",
      fillingStoreTitle: "Filling {name}…",
      syncingToStore: "Syncing {n} items to {chain}…",
      cartSynced: "Cart Synced ✓",
      browserHandoffReady: "Browser Handoff Ready",
      badgeMode: "Mode: {mode}",
      badgeFailedCount: "{n} failed",
      thStatus: "Status",
      toastCartPrepared: "Cart prepared for {name}",
      cartFillErrorTitle: "Cart Fill Error",
      handoffDirectBadge: "{platform} · Direct Product Links (Safe Mode)",
      badgeItems: "Items {amount}",
      badgeService: "Service {amount}",
      badgeSmallOrder: "Small-order {amount}",
      badgeTotalStrong: "Total {amount}",
      missingBanner: "Missing ({n}):",
      thDone: "Done",
      thProductClick: "Product (click to open in app/web)",
      thLineTotal: "Line Total",
      replacedFor: "Replaced:",
      forQuery: "For:",
      btnCopyList: "Copy List",
      btnOpenPlatformStore: "Open {platform} Store ↗",
      toastChecklistCopied: "Copied order checklist with direct links!",
      toastClipboardErr: "Could not access clipboard",

      // Instant comparison view
      noInstantVenuesTitle: "No instant delivery venues returned",
      instantHeroComplete: "★ Best Complete Basket",
      instantHeroCompleteMin: "★ Best Complete · Add {gap} for min",
      instantHeroPartial: "⚠ Best Available ({matched}/{total} · {missing} missing)",
      badgeFoundCount: "{matched}/{total} found{swapped}",
      btnOrderChecklist: "Order Checklist",
      btnOpenShort: "Open ↗",
      btnOpenStoreExt: "Open Store ↗",
      noteFastest: "⚡ Fastest{complete}: <strong dir=\"auto\">{name}</strong> ({eta}, {price})",
      noteCompleteWord: " complete",
      noteYangoBeatsWolt: "⚔️ <strong>Yango Deli</strong> beats best Wolt by <strong>{diff}</strong>",
      noteWoltBeatsYango: "⚔️ <strong>Wolt</strong> ({name}) beats Yango Deli by <strong>{diff}</strong>",
      noteWoltBetterCov: "⚔️ <strong>Wolt</strong> ({name}) has better coverage ({wolt}/{total} vs Yango {yango}/{total})",
      noteYangoBetterCov: "⚔️ <strong>Yango Deli</strong> has better coverage ({yango}/{total} vs Wolt {wolt}/{total})",
      noteBenchSaves: "saves {amount}",
      noteBenchPremium: "+{amount} vs scheduled",
      noteBenchmark: "📊 vs {name} ({price}): <strong>{diff}</strong>",
      inspectStoreAria: "Inspect store items",
      similarTooltip: "Similar items in stock",
      cibusBadge: "Cibus",
      badgeSmallOrderFee: "Small-order fee (+{fee})",
      badgeFoundPanel: "✓ {n} Found{replaced}",
      badgeReplacedSuffix: " ({n} replaced)",
      badgeSimilarAvail: "⇄ {n} Similar avail",
      badgeOutOfStock: "✕ {n} Out of stock",
      badgeAllMatched: "All {n} items matched",
      missingPanelHead: "✕ Out of stock / missing here ({n}) — pick a similar replacement or skip:",
      btnAutoReplaceAll: "✓ Auto-replace all {n} with top similar",
      exactInStockAt: "Exact item in stock at: {stores}",
      exactOutEverywhere: "Exact item out of stock at all compared stores",
      badgeBottleneck: "Bottleneck",
      btnCloseSearch: "Close search",
      btnSearchStore: "🔍 Search store",
      searchStoreTooltip: "Search this store live for another replacement",
      similarAtStore: "⇄ Similar items in stock at {store}:",
      btnReplace: "✓ Replace",
      searchStorePlaceholder: "Search {store}…",
      searchingStore: "Searching {store}…",
      noStoreSearchMatches: "No matching items found in this store — try a shorter Hebrew word.",
      lowestPriceTag: "★ Lowest price",
      badgeReplaced: "Replaced",
      noItemsMatchedStore: "No items matched in this store.",
      footItems: "Items",
      footCheckout: "Checkout",
      allStoresTitle: "All Stores ({n})",
      allStoresHint: " — click any store to inspect items & swaps above",
      thFees: "Fees",
      detailsSummary: "More details: Side-by-side price matrix{markup}",
      detailsMarkupSuffix: " & Wolt vs Direct markup",
      woltVsDirectTitle: "Wolt vs Direct: {brand}",
      markupMeta: "({n} shared items · item markup {pct})",

      // Compact fees
      feeWoltPlus: "₪0 (W+)",
      feeFreeDeliv: "Free deliv",
      feeDeliv: "{amount} deliv",
      feeSvc: "+{amount} svc",
      feeMin: "+{amount} min",
      feeClub: "-{amount} club",

      // Units, modes, statuses
      unit_unit: "unit",
      unit_kg: "kg",
      unit_100g: "100g",
      unit_100ml: "100ml",
      unit_l: "L",
      unit_liter: "L",
      mode_replace: "replace",
      mode_merge: "merge",
      status_added: "added",
      status_planned: "planned",
      status_failed: "failed",
      status_skipped: "skipped",
      platLabel_direct: "Direct Express",
      estPrefix: "Est.",
    },
  };

  function loadSavedShoppingList() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY_LIST);
      if (!raw) return [];
      const arr = JSON.parse(raw);
      return Array.isArray(arr) ? arr.filter((x) => x && x.id && x.name) : [];
    } catch {
      return [];
    }
  }

  function saveShoppingList(list) {
    try {
      localStorage.setItem(STORAGE_KEY_LIST, JSON.stringify(list));
    } catch {}
  }

  const initPrefs = resolveInitialPrefs();

  const state = {
    lang: initPrefs.lang,
    theme: initPrefs.theme,
    activeTab: "basket",
    basketMode: "resolve", // "resolve" | "supermcp"
    basketChannel: "online",
    searchCat: "supermarket",
    searchSort: "price",
    selectedCartChain: "rami_levy",
    shoppingList: loadSavedShoppingList(),
    allowCheaperBrands: false,
    catalogStatus: null,
    bulkReviewItems: [],
    lastSearchResults: null,
    lastInstantSearchResults: null,
    lastBasketResolution: null,
    lastSuperMcpResult: null,
    lastBasketResultType: null, // "resolve" | "supermcp"
    lastInstantResult: null,
    lastLiveCart: null, // { chain, data }
    instantActiveVenueId: null,
    instantSkippedItems: new Set(),
    instantAcceptedSwaps: new Map(),
    instantOpenSearchKey: null,
    instantLiveSearchCache: new Map(),
    basketSkippedItems: { supermarket: new Set(), produce: new Set(), single: new Set() },
    basketAcceptedSwaps: { supermarket: new Map(), produce: new Map(), single: new Map() },
    instantVenuesData: null,
    instantSort: "value",
    instantCustomLat: null,
    instantCustomLon: null,
    instantSelectedWoltSlugs: new Set(),
    instantPlatforms: {
      wolt_market: true,
      wolt_chains: true,
      yango_deli: true,
      direct_express: true,
      good_pharm: false,
      scheduled_benchmark: true,
    },
    chainsStatus: null,
    discounts: null,
    preferences: null,
  };

  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => Array.from(document.querySelectorAll(sel));

  function t(key, vars = null) {
    const dict = I18N[state.lang] || I18N.he;
    let str = dict[key] ?? I18N.en[key] ?? key;
    if (vars) {
      for (const [k, v] of Object.entries(vars)) {
        str = str.replaceAll(`{${k}}`, v === null || v === undefined ? "" : String(v));
      }
    }
    return str;
  }

  function esc(str) {
    if (str === null || str === undefined) return "";
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function ltr(innerHtml) {
    return `<span class="ltr-iso" dir="ltr">${innerHtml}</span>`;
  }

  function nisIso(val, prefix = "") {
    if (val === null || val === undefined || Number.isNaN(Number(val))) return "—";
    return ltr(`${esc(prefix)}${esc(fmtNis(val))}`);
  }

  function round2(n) {
    return Math.round((Number(n) || 0) * 100) / 100;
  }

  function medianNum(arr) {
    const nums = arr.filter((x) => typeof x === "number" && !Number.isNaN(x) && x > 0).sort((a, b) => a - b);
    if (!nums.length) return 0;
    const mid = Math.floor(nums.length / 2);
    return nums.length % 2 ? nums[mid] : (nums[mid - 1] + nums[mid]) / 2;
  }

  function getSubOptions(item, storeKey) {
    const opts = (item?.substitute_options || {})[storeKey];
    if (Array.isArray(opts) && opts.length) return opts;
    const single = (item?.substitutes || {})[storeKey];
    return single ? [single] : [];
  }

  function extractQuickSearchSeed(query) {
    if (!query) return "";
    const noise = new Set([
      "קרטון", "בקרטון", "פקק", "בקופסה", "קופסה", "ארוזות", "ארוז", "ארוזים",
      "פרוס", "פרוסות", "פרוסים", "בקטנה", "שקית", "בקבוק", "מארז", "יחידות", "יח",
      "בפיקוח", "מפוקח", "מהדרין", "טרי", "שחור", "xl", "l", "m", "s",
    ]);
    const cleaned = String(query)
      .replace(/[+/|()\[\],–—\-"'״׳]+/g, " ")
      .replace(/\d+(?:\.\d+)?\s*(?:גרם|גר|ג|קג|קילו|ליטר|לי|ל|מל|יחידות|יח|kg|g|ml|l)\b/gi, " ");
    const toks = cleaned.split(/\s+/).filter((t) => t && !/^\d+$/.test(t) && !noise.has(t.toLowerCase()));
    return toks.slice(0, 2).join(" ") || String(query).trim();
  }

  function shouldShowForQuery(query, matchName, isSwap = false) {
    if (isSwap) return true;
    if (!query || !matchName) return false;
    const q = String(query).trim();
    const m = String(matchName).trim();
    if (!q || !m) return false;
    if (/^[a-zA-Z0-9\s%'".,-]+$/.test(q) && /[\u0590-\u05FF]/.test(m)) return true;
    const norm = (s) =>
      s.toLowerCase()
        .replace(/["'״׳+/\-–—(),.]+/g, " ")
        .replace(/\d+(?:\.\d+)?\s*(?:גרם|גר|ג|קג|קילו|ליטר|לי|ל|מל|יחידות|יח|kg|g|ml|l)\b/gi, " ")
        .split(/\s+/)
        .filter((t) => t.length >= 2 && !/^\d+$/.test(t));
    const qToks = norm(q);
    if (!qToks.length) return false;
    const mNorm = norm(m).join(" ");
    let hits = 0;
    for (const tok of qToks) {
      if (mNorm.includes(tok)) hits++;
    }
    return hits / qToks.length < 0.4;
  }

  function fmtNis(val) {
    if (val === null || val === undefined || Number.isNaN(Number(val))) return "—";
    return `₪${Number(val).toLocaleString("en-IL", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  }

  function fmtQtyText(qty, unit) {
    if (unit === "kg") return state.lang === "he" ? `${qty} ק"ג` : `${qty} kg`;
    return `x${qty}`;
  }

  function fmtUnitBase(base) {
    const key = `unit_${String(base || "unit").toLowerCase()}`;
    return (I18N[state.lang] && I18N[state.lang][key]) || base || t("unit_unit");
  }

  function fmtStatus(st) {
    const key = `status_${String(st || "").toLowerCase()}`;
    return (I18N[state.lang] && I18N[state.lang][key]) || st || "";
  }

  function fmtMode(mode) {
    const key = `mode_${String(mode || "").toLowerCase()}`;
    return (I18N[state.lang] && I18N[state.lang][key]) || mode || "";
  }

  function fmtChainName(chainId) {
    const map = {
      rami_levy: "chainRamiLevy",
      shufersal: "chainShufersal",
      tiv_taam: "chainTivTaam",
      wolt_market: "chainWoltMarket",
    };
    if (map[chainId]) return t(map[chainId]);
    const found = (state.chainsStatus?.chains || []).find((c) => c.chain === chainId);
    return found?.display_name || chainId;
  }

  function fmtPlatformLabel(platform, label) {
    if (platform === "wolt") return label || "Wolt";
    if (platform === "yango_deli") return label || "Yango Deli";
    if (!label || label === "Direct Express") return t("platLabel_direct");
    return label;
  }

  function fmtDateTs(ts) {
    if (!ts) return "—";
    try {
      const d = typeof ts === "number" ? new Date(ts * 1000) : new Date(ts);
      return d.toLocaleString(state.lang === "he" ? "he-IL" : "en-GB", {
        day: "2-digit",
        month: "short",
        hour: "2-digit",
        minute: "2-digit",
      });
    } catch {
      return String(ts);
    }
  }

  function showToast(msg, isError = false) {
    const c = $("#toastContainer");
    const el = document.createElement("div");
    el.className = `toast${isError ? " error" : ""}`;
    el.textContent = msg;
    c.appendChild(el);
    setTimeout(() => el.remove(), 4000);
  }

  async function apiFetch(path, options = {}) {
    const resp = await fetch(path, {
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
      ...options,
    });
    if (!resp.ok) {
      let msg = `HTTP ${resp.status}`;
      try {
        const d = await resp.json();
        if (d.detail) msg = typeof d.detail === "string" ? d.detail : JSON.stringify(d.detail);
      } catch {}
      throw new Error(msg);
    }
    return resp.json();
  }

  function renderLoading(container, msg) {
    container.innerHTML = `<div class="loading-state"><div class="spinner"></div><p>${esc(msg)}</p></div>`;
  }

  function renderError(container, err) {
    container.innerHTML = `<div class="empty-state"><div class="empty-icon">⚠️</div><h2>${esc(t("errorHeading"))}</h2><p>${esc(err.message || String(err))}</p></div>`;
  }

  function updateThemeUI() {
    document.documentElement.dataset.theme = state.theme;
    const btn = $("#themeToggleBtn");
    if (btn) {
      btn.textContent = state.theme === "dark" ? t("themeToLight") : t("themeToDark");
      btn.setAttribute("aria-label", t("themeToggleAria"));
    }
  }

  function updateVenuePickerToggleText() {
    const btn = $("#toggleVenuePickerBtn");
    const wrap = $("#instantVenuePickerWrap");
    if (!btn || !wrap) return;
    const isHidden = wrap.classList.contains("hidden");
    const arrow = isHidden ? "▾" : "▴";
    const cnt = state.instantSelectedWoltSlugs.size;
    const base = cnt ? t("btnCustomizeWoltSelected", { n: cnt }) : t("btnCustomizeWolt");
    btn.textContent = `${base} ${arrow}`;
  }

  function updateGeoButtonText() {
    const btn = $("#instantGeoBtn");
    if (!btn || btn.disabled) return;
    btn.textContent =
      state.instantCustomLat != null && state.instantCustomLon != null
        ? t("btnGpsActive")
        : t("btnUseLocation");
  }

  function applyStaticTranslations() {
    document.documentElement.lang = state.lang;
    document.documentElement.dir = state.lang === "he" ? "rtl" : "ltr";
    document.title = t("docTitle");

    $$("[data-i18n]").forEach((el) => {
      el.textContent = t(el.dataset.i18n);
    });
    $$("[data-i18n-html]").forEach((el) => {
      el.innerHTML = t(el.dataset.i18nHtml);
    });
    $$("[data-i18n-placeholder]").forEach((el) => {
      el.placeholder = t(el.dataset.i18nPlaceholder);
    });
    $$("[data-i18n-title]").forEach((el) => {
      el.title = t(el.dataset.i18nTitle);
    });
    $$("[data-i18n-aria]").forEach((el) => {
      el.setAttribute("aria-label", t(el.dataset.i18nAria));
    });

    // City select localized option labels (values remain Hebrew for backend API)
    const citySel = $("#instantCity");
    if (citySel) {
      Array.from(citySel.options).forEach((opt) => {
        const lbl = state.lang === "he" ? opt.dataset.he : opt.dataset.en;
        if (lbl) opt.textContent = lbl;
      });
    }

    const langBtn = $("#langToggleBtn");
    if (langBtn) {
      langBtn.textContent = t("langToggleLabel");
      langBtn.setAttribute("aria-label", t("langToggleAria"));
    }

    updateThemeUI();
    updateVenuePickerToggleText();
    updateGeoButtonText();
  }

  function rerenderDynamicViews() {
    updateCatalogPill();
    updateHeaderStats();
    updateInstantStatusStrip();
    renderShoppingLists();

    if (state.lastBasketResultType === "supermcp" && state.lastSuperMcpResult) {
      renderSuperMcpResults(state.lastSuperMcpResult);
    } else if (state.lastBasketResolution) {
      renderBasketResolution(state.lastBasketResolution);
    }

    if (state.lastInstantResult) {
      renderInstantComparison(state.lastInstantResult);
    }
    if (state.instantVenuesData) {
      renderInstantVenuePicker();
    }

    if (state.searchCat === "instant" && state.lastInstantSearchResults) {
      renderInstantSearchResults(state.lastInstantSearchResults);
    } else if (state.lastSearchResults) {
      renderSearchResults(state.lastSearchResults);
    }

    if (state.lastLiveCart) {
      renderLiveCart(state.lastLiveCart.chain, state.lastLiveCart.data);
    }

    if (state.preferences) {
      renderMemory();
    }
    if (state.chainsStatus) {
      renderChains();
    }

    const bulkModal = $("#bulkModal");
    const bulkRev = $("#bulkReviewStep");
    if (bulkModal && !bulkModal.classList.contains("hidden") && bulkRev && !bulkRev.classList.contains("hidden")) {
      renderBulkReview();
    }
  }

  function setLang(nextLang, persist = true) {
    const valid = nextLang === "en" ? "en" : "he";
    const changed = valid !== state.lang;
    state.lang = valid;
    if (persist) setSharedPref(PREF_LANG, valid);
    applyStaticTranslations();
    if (changed) rerenderDynamicViews();
  }

  function setTheme(nextTheme, persist = true) {
    const valid = nextTheme === "light" ? "light" : "dark";
    state.theme = valid;
    if (persist) setSharedPref(PREF_THEME, valid);
    updateThemeUI();
  }

  function syncSharedPrefsFromBrowser() {
    const storedLang = getStoredPref(PREF_LANG);
    const storedTheme = getStoredPref(PREF_THEME);
    if ((storedLang === "he" || storedLang === "en") && storedLang !== state.lang) {
      setLang(storedLang, false);
    }
    if ((storedTheme === "light" || storedTheme === "dark") && storedTheme !== state.theme) {
      setTheme(storedTheme, false);
    }
  }

  window.addEventListener("focus", syncSharedPrefsFromBrowser);
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) syncSharedPrefsFromBrowser();
  });

  // Wire header controls
  const portalLink = $("#portalAppsLink");
  if (portalLink) {
    portalLink.href = `https://${window.location.hostname}:8443/`;
  }
  $("#langToggleBtn")?.addEventListener("click", () => {
    setLang(state.lang === "he" ? "en" : "he", true);
  });
  $("#themeToggleBtn")?.addEventListener("click", () => {
    setTheme(state.theme === "dark" ? "light" : "dark", true);
  });

  // --- Tabs ---
  function switchTab(tabId) {
    state.activeTab = tabId;
    $$(".tab").forEach((b) => {
      const active = b.dataset.tab === tabId;
      b.classList.toggle("active", active);
      b.setAttribute("aria-selected", active ? "true" : "false");
    });
    $$(".panel").forEach((p) => p.classList.toggle("active", p.id === `panel-${tabId}`));
    if (tabId === "instant" && !state.instantVenuesData) loadInstantVenues();
    if (tabId === "memory" && !state.preferences) loadMemory();
    if (tabId === "chains" && !state.chainsStatus) loadChainsAndDiscounts();
    if (window.location.hash !== `#${tabId}`) history.replaceState(null, "", `#${tabId}`);
  }

  $$(".tab").forEach((b) => b.addEventListener("click", () => switchTab(b.dataset.tab)));

  // =========================================================================
  // CLOSED ISRAELI CATALOG: AUTOCOMPLETE, STRUCTURED SHOPPING LIST & BULK PASTE
  // =========================================================================

  function fmtPriceRange(it) {
    if (it.is_produce) return t("freshProduceRange", { size: it.size_label || (state.lang === "he" ? '1 ק"ג' : "1 kg") });
    if (it.min_price_nis != null && it.max_price_nis != null) {
      if (Math.abs(it.min_price_nis - it.max_price_nis) < 0.05) {
        return `~${fmtNis(it.min_price_nis)}`;
      }
      return `${fmtNis(it.min_price_nis)}–${fmtNis(it.max_price_nis)}`;
    }
    return "";
  }

  function thumbHtml(it, sizeClass = "ac-thumb") {
    const emoji = it.is_produce ? "🥬" : "🛒";
    if (it.image_url) {
      return `<img class="${sizeClass}" src="${esc(it.image_url)}" alt="" loading="lazy" onerror="this.outerHTML='<div class=&quot;ac-thumb-fallback&quot;>${emoji}</div>'" />`;
    }
    return `<div class="ac-thumb-fallback">${emoji}</div>`;
  }

  function addCatalogProductToList(prod, qty = 1, unitOverride = null, { silent = false } = {}) {
    if (!prod || !prod.id) return;
    const addQty = Math.max(0.25, Number(qty) || 1);
    const existing = state.shoppingList.find((x) => x.id === prod.id);
    if (existing) {
      existing.quantity = Math.round((existing.quantity + addQty) * 100) / 100;
      if (!silent) showToast(t("toastUpdatedQty", { name: prod.name, qty: fmtQtyText(existing.quantity, existing.unit) }));
    } else {
      state.shoppingList.push({
        id: prod.id,
        barcode: prod.barcode || null,
        name: prod.name,
        generic_name: prod.generic_name || prod.name,
        brand: prod.brand || null,
        size_label: prod.size_label || null,
        unit: unitOverride || prod.unit || (prod.is_weighted ? "kg" : "unit"),
        is_produce: Boolean(prod.is_produce),
        is_weighted: Boolean(prod.is_weighted),
        chain_count: prod.chain_count || 1,
        min_price_nis: prod.min_price_nis ?? null,
        max_price_nis: prod.max_price_nis ?? null,
        image_url: prod.image_url || null,
        quantity: addQty,
        lock_brand: false,
        brand_override: null,
      });
      if (!silent) showToast(t("toastAddedItem", { name: prod.name }));
    }
    saveShoppingList(state.shoppingList);
    renderShoppingLists();
  }

  function isItemExactLocked(it) {
    if (it.brand_override === "exact") return true;
    if (it.brand_override === "any") return false;
    return !state.allowCheaperBrands || Boolean(it.lock_brand);
  }

  function buildApiPayloadItems() {
    return state.shoppingList.map((it) => {
      const locked = isItemExactLocked(it);
      return {
        catalog_id: it.id,
        name: it.name,
        query: it.name,
        generic_query: it.generic_name || it.name,
        barcode: it.barcode || null,
        brand: it.brand || null,
        size_label: it.size_label || null,
        quantity: it.quantity || 1,
        unit: it.unit || "unit",
        is_produce: Boolean(it.is_produce),
        lock_brand: locked,
      };
    });
  }

  function syncCheaperBrandsToggles(val) {
    state.allowCheaperBrands = Boolean(val);
    for (const it of state.shoppingList) {
      it.brand_override = null;
      it.lock_brand = false;
    }
    saveShoppingList(state.shoppingList);
    const bCb = $("#basketPrivateLabel");
    const iCb = $("#instantPrivateLabel");
    if (bCb) bCb.checked = state.allowCheaperBrands;
    if (iCb) iCb.checked = state.allowCheaperBrands;
    renderShoppingLists();
  }

  $("#basketPrivateLabel").addEventListener("change", (e) => syncCheaperBrandsToggles(e.target.checked));
  $("#instantPrivateLabel").addEventListener("change", (e) => syncCheaperBrandsToggles(e.target.checked));

  function renderShoppingLists() {
    const list = state.shoppingList;
    const prodCount = list.filter((x) => x.is_produce).length;
    const pkgCount = list.length - prodCount;
    const itemsWord = list.length === 1 ? t("itemSingular") : t("itemPlural");
    const countTxt = list.length
      ? t("basketListCount", {
          total: list.length,
          itemsWord,
          pkg: pkgCount,
          prodPart: prodCount ? t("basketListProdPart", { prod: prodCount }) : "",
        })
      : t("basketListEmptyCount");

    const bLbl = $("#basketListCountLabel");
    const iLbl = $("#instantListCountLabel");
    if (bLbl) bLbl.textContent = countTxt;
    if (iLbl) {
      iLbl.textContent = list.length
        ? t("instantListCount", { total: list.length, itemsWord })
        : t("instantListEmptyCount");
    }

    const renderInto = (container) => {
      if (!container) return;
      if (!list.length) {
        container.innerHTML = `<div class="shopping-list-empty">${t("shoppingListEmptyHtml")}</div>`;
        return;
      }

      container.innerHTML = `
        <div class="shopping-list-grid">
          ${list.map((it, idx) => {
            const qtyLabel = fmtQtyText(it.quantity, it.unit);
            const isLocked = isItemExactLocked(it);
            const lockTitle = isLocked ? t("lockExactTitle") : t("lockAnyTitle");
            const rangeStr = fmtPriceRange(it);
            return `
              <div class="sl-row" data-sl-idx="${idx}">
                <div class="sl-main" dir="auto">
                  ${thumbHtml(it, "ac-thumb")}
                  <div class="sl-info">
                    <div class="sl-title">${esc(it.name)}</div>
                    <div class="sl-sub">
                      ${it.brand ? `<span class="badge badge-blue">${esc(it.brand)}</span>` : ""}
                      ${it.size_label && !it.is_produce ? `<span>${esc(it.size_label)}</span>` : ""}
                      ${rangeStr ? `<span>${it.is_produce ? esc(rangeStr) : ltr(esc(rangeStr))}</span>` : ""}
                      ${it.barcode ? `<span class="muted ltr-iso" dir="ltr" style="font-family:monospace;font-size:0.7rem;">#${esc(it.barcode)}</span>` : ""}
                    </div>
                  </div>
                </div>
                <div class="sl-actions">
                  ${!it.is_produce ? `
                    <button type="button" class="sl-lock-btn${isLocked ? " locked" : " unlocked"}" data-sl-action="lock" data-sl-idx="${idx}" aria-pressed="${isLocked ? "true" : "false"}" title="${esc(lockTitle)}">
                      ${esc(isLocked ? t("lockExactBtn") : t("lockAnyBtn"))}
                    </button>
                  ` : ""}
                  <div class="qty-stepper">
                    <button type="button" class="qty-btn" data-sl-action="dec" data-sl-idx="${idx}" aria-label="${esc(t("decQtyAria"))}">−</button>
                    <span class="qty-val" dir="auto">${esc(qtyLabel)}</span>
                    <button type="button" class="qty-btn" data-sl-action="inc" data-sl-idx="${idx}" aria-label="${esc(t("incQtyAria"))}">+</button>
                  </div>
                  <button type="button" class="sl-remove-btn" data-sl-action="remove" data-sl-idx="${idx}" title="${esc(t("removeItemTitle"))}" aria-label="${esc(t("removeItemAria"))}">✕</button>
                </div>
              </div>
            `;
          }).join("")}
        </div>
      `;
    };

    renderInto($("#basketShoppingList"));
    renderInto($("#instantShoppingList"));
  }

  document.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-sl-action]");
    if (!btn) return;
    const idx = Number(btn.dataset.slIdx);
    const action = btn.dataset.slAction;
    const it = state.shoppingList[idx];
    if (!it) return;
    const step = it.unit === "kg" ? 0.5 : 1;
    if (action === "inc") {
      it.quantity = Math.round((it.quantity + step) * 100) / 100;
    } else if (action === "dec") {
      const next = Math.round((it.quantity - step) * 100) / 100;
      if (next <= 0) state.shoppingList.splice(idx, 1);
      else it.quantity = next;
    } else if (action === "lock") {
      const nextLocked = !isItemExactLocked(it);
      it.brand_override = nextLocked ? "exact" : "any";
      it.lock_brand = nextLocked;
    } else if (action === "remove") {
      state.shoppingList.splice(idx, 1);
    }
    saveShoppingList(state.shoppingList);
    renderShoppingLists();
  });

  function mountCatalogAutocomplete({ inputEl, dropdownEl, clearEl = null, mode = "add", onSelect }) {
    if (!inputEl || !dropdownEl) return;
    let debounceTimer = null;
    let abortCtrl = null;
    let items = [];
    let activeIdx = -1;

    function close() {
      dropdownEl.classList.add("hidden");
      dropdownEl.innerHTML = "";
      items = [];
      activeIdx = -1;
    }

    function updateClearBtn() {
      if (clearEl) clearEl.classList.toggle("hidden", !inputEl.value);
    }

    function renderDropdown(query) {
      if (!items.length) {
        dropdownEl.innerHTML = `<div class="ac-empty">${esc(t("acEmpty", { q: query }))}</div>`;
        dropdownEl.classList.remove("hidden");
        return;
      }
      dropdownEl.innerHTML = items.map((it, idx) => {
        const inList = state.shoppingList.find((x) => x.id === it.id);
        const pillText = mode === "search"
          ? t("acSearchPill")
          : (inList ? t("acInListPill", { qty: fmtQtyText(inList.quantity, inList.unit) }) : t("acAddPill"));
        const chWord = it.chain_count === 1 ? t("chainSingular") : t("chainPlural");
        const rangeStr = fmtPriceRange(it);
        return `
          <div class="ac-item${idx === activeIdx ? " active" : ""}" data-ac-idx="${idx}" role="option" aria-selected="${idx === activeIdx}">
            <div class="ac-item-main" dir="auto">
              ${thumbHtml(it, "ac-thumb")}
              <div class="ac-item-text">
                <div class="ac-item-title">${esc(it.name)}</div>
                <div class="ac-item-meta">
                  ${it.brand ? `<span class="badge badge-blue">${esc(it.brand)}</span>` : ""}
                  ${it.size_label && !it.is_produce ? `<span>${esc(it.size_label)}</span>` : ""}
                  ${it.is_produce
                    ? `<span style="color:var(--green-text);">${esc(t("freshProduceTag"))}</span>`
                    : `<span>${esc(t("chainsCountLabel", { n: it.chain_count, word: chWord }))}</span>`}
                  ${rangeStr && !it.is_produce ? `<span>· ${ltr(esc(rangeStr))}</span>` : ""}
                </div>
              </div>
            </div>
            <span class="ac-add-pill${inList && mode === "add" ? " in-list" : ""}">${esc(pillText)}</span>
          </div>
        `;
      }).join("");
      dropdownEl.classList.remove("hidden");
    }

    function highlight(newIdx) {
      if (!items.length) return;
      activeIdx = ((newIdx % items.length) + items.length) % items.length;
      dropdownEl.querySelectorAll(".ac-item").forEach((el, i) => {
        el.classList.toggle("active", i === activeIdx);
        el.setAttribute("aria-selected", i === activeIdx ? "true" : "false");
        if (i === activeIdx) el.scrollIntoView({ block: "nearest" });
      });
    }

    function choose(idx) {
      const picked = items[idx];
      if (!picked) return;
      onSelect(picked);
      if (mode === "add") {
        inputEl.value = "";
        updateClearBtn();
        close();
        inputEl.focus();
      } else {
        close();
      }
    }

    async function fetchSuggestions(q) {
      if (abortCtrl) abortCtrl.abort();
      abortCtrl = new AbortController();
      try {
        const qs = new URLSearchParams({ q, limit: "12" });
        const resp = await fetch(`/api/catalog/autocomplete?${qs.toString()}`, { signal: abortCtrl.signal });
        if (!resp.ok) return;
        const data = await resp.json();
        items = data.items || [];
        activeIdx = items.length ? 0 : -1;
        renderDropdown(q);
      } catch (err) {
        if (err.name !== "AbortError") close();
      }
    }

    inputEl.addEventListener("input", () => {
      updateClearBtn();
      const q = inputEl.value.trim();
      clearTimeout(debounceTimer);
      if (!q) {
        close();
        return;
      }
      debounceTimer = setTimeout(() => fetchSuggestions(q), 85);
    });

    inputEl.addEventListener("keydown", (e) => {
      if (dropdownEl.classList.contains("hidden")) return;
      if (e.key === "ArrowDown") {
        e.preventDefault();
        highlight(activeIdx + 1);
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        highlight(activeIdx - 1);
      } else if (e.key === "Enter" && activeIdx >= 0 && items[activeIdx]) {
        e.preventDefault();
        choose(activeIdx);
      } else if (e.key === "Escape") {
        close();
      }
    });

    dropdownEl.addEventListener("mousedown", (e) => {
      const row = e.target.closest(".ac-item");
      if (!row) return;
      e.preventDefault();
      choose(Number(row.dataset.acIdx));
    });

    if (clearEl) {
      clearEl.addEventListener("click", () => {
        inputEl.value = "";
        updateClearBtn();
        close();
        inputEl.focus();
      });
    }

    document.addEventListener("click", (e) => {
      if (!inputEl.contains(e.target) && !dropdownEl.contains(e.target)) close();
    });
  }

  mountCatalogAutocomplete({
    inputEl: $("#basketCatalogInput"),
    dropdownEl: $("#basketAcDropdown"),
    clearEl: $("#basketAcClear"),
    mode: "add",
    onSelect: (prod) => addCatalogProductToList(prod),
  });

  mountCatalogAutocomplete({
    inputEl: $("#instantCatalogInput"),
    dropdownEl: $("#instantAcDropdown"),
    clearEl: $("#instantAcClear"),
    mode: "add",
    onSelect: (prod) => addCatalogProductToList(prod),
  });

  mountCatalogAutocomplete({
    inputEl: $("#searchQuery"),
    dropdownEl: $("#searchAcDropdown"),
    mode: "search",
    onSelect: (prod) => {
      $("#searchQuery").value = prod.name;
      $("#searchBrand").value = prod.brand || "";
      $("#searchBarcode").value = prod.barcode || "";
      $("#searchForm").requestSubmit();
    },
  });

  async function loadLinesViaCatalog(lines, { replace = true, label = "" } = {}) {
    const clean = (lines || []).map((s) => String(s || "").trim()).filter(Boolean);
    if (!clean.length) return;
    try {
      const data = await apiFetch("/api/catalog/match_bulk", {
        method: "POST",
        body: JSON.stringify({ lines: clean, alts_limit: 2 }),
      });
      if (replace) state.shoppingList = [];
      let added = 0;
      for (const m of data.matches || []) {
        if (m.best) {
          addCatalogProductToList(m.best, m.quantity || 1, m.unit || null, { silent: true });
          added++;
        }
      }
      saveShoppingList(state.shoppingList);
      renderShoppingLists();
      showToast(t("toastLoadedCatalog", { n: added, label: label || t("labelSampleList") }));
    } catch (err) {
      showToast(t("toastMatchFailed", { label: label || t("labelSampleList"), err: err.message }), true);
    }
  }

  function openBulkModal(prefillText = "", replaceDefault = false) {
    $("#bulkPasteTextarea").value = prefillText;
    $("#bulkReplaceExisting").checked = replaceDefault;
    $("#bulkInputStep").classList.remove("hidden");
    $("#bulkReviewStep").classList.add("hidden");
    $("#bulkConfirmAddBtn").classList.add("hidden");
    $("#bulkModal").classList.remove("hidden");
    setTimeout(() => $("#bulkPasteTextarea").focus(), 40);
  }

  function closeBulkModal() {
    $("#bulkModal").classList.add("hidden");
  }

  $("#basketBulkPasteBtn").addEventListener("click", () => openBulkModal("", false));
  $("#instantBulkPasteBtn").addEventListener("click", () => openBulkModal("", false));
  $("#bulkModalClose").addEventListener("click", closeBulkModal);
  $("#bulkCancelBtn").addEventListener("click", closeBulkModal);
  $("#bulkModal").addEventListener("click", (e) => {
    if (e.target === $("#bulkModal")) closeBulkModal();
  });
  $("#bulkBackBtn").addEventListener("click", () => {
    $("#bulkInputStep").classList.remove("hidden");
    $("#bulkReviewStep").classList.add("hidden");
    $("#bulkConfirmAddBtn").classList.add("hidden");
  });

  function renderBulkReview() {
    const rows = state.bulkReviewItems;
    const matchedCount = rows.filter((r) => r.checked && r.selected).length;
    const arrow = state.lang === "he" ? "←" : "→";
    $("#bulkReviewSummary").textContent = t("bulkReviewSummary", { matched: matchedCount, total: rows.length });
    $("#bulkConfirmAddBtn").textContent = t("btnBulkConfirmCount", {
      n: matchedCount,
      word: matchedCount === 1 ? t("itemSingular") : t("itemPlural"),
    });
    $("#bulkConfirmAddBtn").disabled = matchedCount === 0;

    $("#bulkReviewList").innerHTML = rows.map((row, idx) => {
      const sel = row.selected;
      const options = [row.best, ...(row.alternatives || [])].filter(Boolean);
      const confBadge = !sel
        ? `<span class="badge badge-warn">${esc(t("bulkConfNone"))}</span>`
        : row.confidence === "high"
          ? `<span class="badge badge-double">${esc(t("bulkConfHigh"))}</span>`
          : row.confidence === "medium"
            ? `<span class="badge badge-blue">${esc(t("bulkConfMed"))}</span>`
            : `<span class="badge badge-warn">${esc(t("bulkConfVerify"))}</span>`;
      const qtyTxt = fmtQtyText(row.quantity, row.unit);
      return `
        <div class="bulk-row${!sel ? " unmatched" : ""}" data-bulk-idx="${idx}">
          <div class="bulk-row-top">
            <label class="bulk-row-check" dir="auto">
              <input type="checkbox" class="bulk-cb" data-bulk-idx="${idx}" ${row.checked && sel ? "checked" : ""} ${!sel ? "disabled" : ""} />
              <div style="min-width:0;">
                <div style="font-size:0.76rem;color:var(--muted);">${esc(t("bulkPastedLabel"))} <strong>${esc(row.raw)}</strong> <span class="badge">${esc(qtyTxt)}</span></div>
                <div style="font-weight:600;font-size:0.9rem;color:${sel ? "var(--text)" : "var(--red-text)"};">
                  ${sel ? `${arrow} ${esc(sel.name)}${sel.size_label && !sel.is_produce ? ` (${esc(sel.size_label)})` : ""}` : esc(t("bulkNotFound"))}
                </div>
              </div>
            </label>
            <div class="badges-row">${confBadge}</div>
          </div>
          ${options.length > 1 ? `
            <div class="bulk-alts" dir="auto">
              <span class="muted" style="font-size:0.72rem;">${esc(t("bulkPickLabel"))}</span>
              ${options.map((opt, optIdx) => `
                <button type="button" class="bulk-alt-chip${sel && opt.id === sel.id ? " selected" : ""}" data-bulk-swap="${idx}" data-opt-idx="${optIdx}">
                  ${esc(opt.name)}${opt.brand && !opt.name.includes(opt.brand) ? ` (${esc(opt.brand)})` : ""}${opt.min_price_nis ? ` · ${nisIso(opt.min_price_nis)}` : ""}
                </button>
              `).join("")}
            </div>
          ` : ""}
        </div>
      `;
    }).join("");
  }

  $("#bulkReviewList").addEventListener("change", (e) => {
    const cb = e.target.closest(".bulk-cb");
    if (!cb) return;
    const idx = Number(cb.dataset.bulkIdx);
    if (state.bulkReviewItems[idx]) {
      state.bulkReviewItems[idx].checked = cb.checked;
      renderBulkReview();
    }
  });

  $("#bulkReviewList").addEventListener("click", (e) => {
    const btn = e.target.closest("[data-bulk-swap]");
    if (!btn) return;
    const idx = Number(btn.dataset.bulkSwap);
    const optIdx = Number(btn.dataset.optIdx);
    const row = state.bulkReviewItems[idx];
    if (!row) return;
    const options = [row.best, ...(row.alternatives || [])].filter(Boolean);
    if (options[optIdx]) {
      row.selected = options[optIdx];
      row.checked = true;
      renderBulkReview();
    }
  });

  $("#bulkMatchBtn").addEventListener("click", async () => {
    const text = $("#bulkPasteTextarea").value.trim();
    if (!text) {
      showToast(t("toastPasteFirst"), true);
      return;
    }
    const btn = $("#bulkMatchBtn");
    btn.disabled = true;
    btn.textContent = t("btnBulkMatching");
    try {
      const data = await apiFetch("/api/catalog/match_bulk", {
        method: "POST",
        body: JSON.stringify({ text, alts_limit: 4 }),
      });
      state.bulkReviewItems = (data.matches || []).map((m) => ({
        ...m,
        selected: m.best || null,
        checked: Boolean(m.best),
      }));
      $("#bulkInputStep").classList.add("hidden");
      $("#bulkReviewStep").classList.remove("hidden");
      $("#bulkConfirmAddBtn").classList.remove("hidden");
      renderBulkReview();
    } catch (err) {
      showToast(t("toastBulkError", { err: err.message }), true);
    } finally {
      btn.disabled = false;
      btn.textContent = t("btnBulkMatch");
    }
  });

  $("#bulkConfirmAddBtn").addEventListener("click", () => {
    const replace = $("#bulkReplaceExisting").checked;
    if (replace) state.shoppingList = [];
    let added = 0;
    for (const row of state.bulkReviewItems) {
      if (row.checked && row.selected) {
        addCatalogProductToList(row.selected, row.quantity || 1, row.unit || null, { silent: true });
        added++;
      }
    }
    saveShoppingList(state.shoppingList);
    renderShoppingLists();
    closeBulkModal();
    showToast(t("toastBulkAdded", { n: added, word: added === 1 ? t("itemSingular") : t("itemPlural") }));
  });

  function updateCatalogPill() {
    const el = $("#statCatalog");
    if (!el) return;
    const st = state.catalogStatus;
    if (!st) {
      el.textContent = t("statCatalogLoading");
      return;
    }
    const k = st.total_products >= 1000 ? `${(st.total_products / 1000).toFixed(1)}k` : String(st.total_products || 0);
    el.textContent = st.ready
      ? t("statCatalogReady", { k, chains: st.chains_synced })
      : t("statCatalogSyncing");
  }

  async function loadCatalogStatus() {
    try {
      const st = await apiFetch("/api/catalog/status");
      state.catalogStatus = st;
      updateCatalogPill();
    } catch {}
  }

  // --- Basket Compare ---
  const SAMPLE_LIST_LINES = [
    "חלב תנובה 3% 1 ליטר x2",
    "קוטג' תנובה 5%",
    "לחם אחיד פרוס",
    "ביצים ארוזות L",
    "גבינה צהובה עמק 28%",
    "עגבניות 1 ק\"ג",
    "מלפפונים 1 ק\"ג",
    "בננות 1 ק\"ג",
    "אבוקדו",
  ];

  $("#loadSampleBtn").addEventListener("click", () => {
    loadLinesViaCatalog(SAMPLE_LIST_LINES, { replace: true, label: t("labelSampleList") });
  });

  $("#clearBasketBtn").addEventListener("click", () => {
    state.shoppingList = [];
    saveShoppingList(state.shoppingList);
    renderShoppingLists();
    $("#basketCatalogInput").focus();
  });

  $("#jumpInstantFromBasketBtn").addEventListener("click", () => {
    const cityVal = $("#basketCity").value.trim();
    if (cityVal) {
      const sel = $("#instantCity");
      const opt = Array.from(sel.options).find(
        (o) =>
          o.value === cityVal ||
          (o.dataset.en || "").toLowerCase().includes(cityVal.toLowerCase()) ||
          o.text.toLowerCase().includes(cityVal.toLowerCase())
      );
      if (opt) sel.value = opt.value;
    }
    switchTab("instant");
    if (state.shoppingList.length) $("#instantForm").requestSubmit();
  });

  $("#loadLastCartBtn").addEventListener("click", async () => {
    try {
      if (!state.preferences) await loadMemory();
      const hist = state.preferences?.history || [];
      if (!hist.length) {
        showToast(t("toastNoPastCart"), true);
        return;
      }
      const latest = hist[0];
      const lines = (latest.items || []).map((it) => {
        const q = it.query || it.name || "";
        return it.quantity && it.quantity !== 1 ? `${q} x${it.quantity}` : q;
      }).filter(Boolean);
      await loadLinesViaCatalog(lines, { replace: true, label: t("labelLastCart", { chain: fmtChainName(latest.chain) }) });
    } catch (err) {
      showToast(err.message, true);
    }
  });

  $$("#basketModeSeg .seg-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.basketMode = btn.dataset.mode;
      $$("#basketModeSeg .seg-btn").forEach((b) => b.classList.toggle("active", b === btn));
      $("#splitProduceWrap").classList.toggle("hidden", state.basketMode === "supermcp");
    });
  });

  $$("#basketChannelSeg .seg-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.basketChannel = btn.dataset.channel;
      $$("#basketChannelSeg .seg-btn").forEach((b) => b.classList.toggle("active", b === btn));
    });
  });

  $("#basketForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!state.shoppingList.length) {
      showToast(t("toastAddItemFirst"), true);
      $("#basketCatalogInput").focus();
      return;
    }

    const structuredItems = buildApiPayloadItems();
    const btn = $("#basketSubmitBtn");
    const container = $("#basketResults");
    btn.disabled = true;

    try {
      if (state.basketMode === "supermcp") {
        renderLoading(container, t("loadingSupermcp", { n: structuredItems.length }));
        const data = await apiFetch("/api/basket/supermcp", {
          method: "POST",
          body: JSON.stringify({
            items: structuredItems,
            city: $("#basketCity").value.trim() || "תל אביב",
            apply_fid_discounts: $("#basketApplyDiscounts").checked,
            allow_private_label: state.allowCheaperBrands,
            max_plans: 12,
          }),
        });
        state.lastSuperMcpResult = data;
        state.lastBasketResultType = "supermcp";
        renderSuperMcpResults(data);
      } else {
        renderLoading(container, t("loadingResolve", { n: structuredItems.length }));
        const data = await apiFetch("/api/basket/resolve", {
          method: "POST",
          body: JSON.stringify({
            items: structuredItems,
            split_produce: $("#basketSplitProduce").checked,
            channel: state.basketChannel,
            apply_discounts: $("#basketApplyDiscounts").checked,
            allow_private_label: state.allowCheaperBrands,
            compact: false,
          }),
        });
        state.lastBasketResolution = data;
        state.lastBasketResultType = "resolve";
        state.basketSkippedItems = { supermarket: new Set(), produce: new Set(), single: new Set() };
        state.basketAcceptedSwaps = { supermarket: new Map(), produce: new Map(), single: new Map() };
        renderBasketResolution(data);
      }
    } catch (err) {
      renderError(container, err);
    } finally {
      btn.disabled = false;
    }
  });

  function computeBasketSectionView(basket, sectionKey) {
    const skipped = state.basketSkippedItems[sectionKey] || new Set();
    const swaps = state.basketAcceptedSwaps[sectionKey] || new Map();
    const allItems = basket.items || [];
    const activeEntries = allItems
      .map((it, idx) => ({ it, idx }))
      .filter(({ idx }) => !skipped.has(idx));
    const totalActive = activeEntries.length;
    const enforceMin = state.basketChannel === "online";

    const itemMeta = new Map();
    for (const { it, idx } of activeEntries) {
      const availChains = [];
      const prices = [];
      for (const s of basket.chain_summaries || []) {
        const m = (it.matches || {})[s.chain];
        if (m) {
          availChains.push(s.display_name);
          prices.push((m.price_nis || 0) * (it.quantity || 1));
        }
      }
      const medCost = it.median_cost_nis > 0 ? it.median_cost_nis : medianNum(prices);
      itemMeta.set(idx, { availChains, medCost });
    }

    const derived = (basket.chain_summaries || []).map((s) => {
      let matchedCount = 0;
      let acceptedSwapCount = 0;
      let availableSwapCount = 0;
      const missingEntries = [];
      const swapEntries = [];
      let subtotal = 0;
      let imputed = 0;

      for (const { it, idx } of activeEntries) {
        const exact = (it.matches || {})[s.chain] || null;
        const subOpts = getSubOptions(it, s.chain);
        const sub = subOpts[0] || null;
        const swapKey = `${s.chain}::${idx}`;
        const chosenSwap = !exact ? (swaps.get(swapKey) || null) : null;
        const eff = exact || chosenSwap;
        if (eff) {
          matchedCount++;
          if (chosenSwap) acceptedSwapCount++;
          const line = (eff.price_nis || 0) * (it.quantity || 1);
          subtotal += line;
          imputed += line;
        } else {
          missingEntries.push({ it, idx, sub, subOpts });
          if (sub) {
            availableSwapCount++;
            swapEntries.push({ it, idx, sub, subOpts });
          }
          imputed += itemMeta.get(idx)?.medCost || 0;
        }
      }

      const subtotalR = round2(subtotal);
      const missingCount = missingEntries.length;
      const isComplete = totalActive > 0 && missingCount === 0;
      const rawFee = s.delivery_fee_nis;
      let effFee = rawFee;
      if (s.free_delivery_threshold_nis != null && matchedCount > 0 && subtotalR >= s.free_delivery_threshold_nis) {
        effFee = 0;
      }
      const minOrder = s.min_order_nis;
      const meetsMin = (minOrder != null && matchedCount > 0) ? (subtotalR >= minOrder) : null;
      const minGap = (minOrder != null && matchedCount > 0 && subtotalR < minOrder) ? round2(minOrder - subtotalR) : 0;

      let clubDisc = s.best_club_discount_nis || 0;
      if (s.best_club_discount_pct && matchedCount > 0) {
        clubDisc = round2(subtotalR * (s.best_club_discount_pct / 100));
      } else if (matchedCount === 0) {
        clubDisc = 0;
      }

      const checkoutTotal = matchedCount > 0 ? round2(Math.max(0, subtotalR + (effFee || 0) - clubDisc)) : 0;
      const untouched = skipped.size === 0 && acceptedSwapCount === 0;
      const effComparable = untouched && s.net_effective_total_nis != null
        ? s.net_effective_total_nis
        : (matchedCount > 0 ? round2(Math.max(0, imputed + (effFee || 0) - clubDisc)) : null);

      const unreachableMin = enforceMin
        && meetsMin === false
        && s.chain !== "wolt_market"
        && minGap > Math.max(60, subtotalR * 0.5);

      let tier;
      if (matchedCount === 0) tier = 3;
      else if (unreachableMin) tier = 2;
      else tier = isComplete ? 0 : 1;

      return {
        ...s,
        matchedCount,
        missingCount,
        acceptedSwapCount,
        availableSwapCount,
        isComplete,
        missingEntries,
        swapEntries,
        subtotalR,
        effFee,
        meetsMin,
        minGap,
        unreachableMin,
        clubDisc,
        checkoutTotal,
        effComparable,
        tier,
      };
    });

    derived.sort((a, b) => (
      (a.tier - b.tier)
      || (a.missingCount - b.missingCount)
      || ((a.effComparable ?? 1e9) - (b.effComparable ?? 1e9))
      || (a.subtotalR - b.subtotalR)
    ));

    const winner = derived.find((s) => s.matchedCount > 0) || null;
    const completeList = derived.filter((s) => s.matchedCount > 0 && s.isComplete);
    const partialList = derived.filter((s) => s.matchedCount > 0 && !s.isComplete);
    const zeroList = derived.filter((s) => s.matchedCount === 0);

    let savingsTip = null;
    if (winner && winner.isComplete && winner.effComparable != null) {
      const cand = partialList.find((s) => {
        if (s.unreachableMin || s.missingCount > 2 || s.effComparable == null) return false;
        const diff = round2(winner.effComparable - s.effComparable);
        return diff >= 15 || (s.availableSwapCount >= s.missingCount && diff >= 8);
      });
      if (cand) {
        savingsTip = {
          chain: cand,
          diff: round2(winner.effComparable - cand.effComparable),
          missingNames: cand.missingEntries.map((e) => e.it.query),
          canCompleteWithSwaps: cand.availableSwapCount >= cand.missingCount,
        };
      }
    }

    return {
      totalActive,
      activeEntries,
      skippedEntries: allItems.map((it, idx) => ({ it, idx })).filter(({ idx }) => skipped.has(idx)),
      itemMeta,
      derived,
      completeList,
      partialList,
      zeroList,
      winner,
      savingsTip,
    };
  }

  function renderSingleBasketSection(basket, title, isProduce = false, sectionKey = "single") {
    if (!basket || !basket.chain_summaries || !basket.chain_summaries.length) return "";
    const view = computeBasketSectionView(basket, sectionKey);
    const {
      totalActive,
      activeEntries,
      skippedEntries,
      itemMeta,
      derived,
      completeList,
      partialList,
      zeroList,
      winner,
      savingsTip,
    } = view;
    const swaps = state.basketAcceptedSwaps[sectionKey] || new Map();
    const topChains = derived.filter((s) => s.matchedCount > 0).slice(0, 4);

    let html = "";

    if (basket.dietary_warnings?.length) {
      html += `<div class="banner"><strong>${esc(t("dietaryAlert"))}</strong> ${basket.dietary_warnings.map(esc).join(" · ")}</div>`;
    }

    if (skippedEntries.length) {
      html += `
        <div class="skipped-items-bar" dir="auto">
          <div class="skipped-chips-wrap">
            <strong>${esc(t("skippedLabel", { n: skippedEntries.length }))}</strong>
            ${skippedEntries.map(({ it, idx }) => `
              <button type="button" class="skipped-chip" data-basket-restore="${esc(sectionKey)}" data-item-idx="${idx}" title="${esc(t("restoreItemTitle"))}">
                <span>${esc(it.query)}</span><span>↩</span>
              </button>
            `).join("")}
          </div>
          <button type="button" class="btn btn-ghost btn-sm" data-basket-restore-all="${esc(sectionKey)}">${esc(t("btnRestoreAll"))}</button>
        </div>
      `;
    }

    if (winner && totalActive > 0) {
      const isPartialHero = !winner.isComplete || winner.unreachableMin;
      const heroTag = winner.isComplete
        ? (winner.unreachableMin
          ? t("heroCompleteBelowMin", { title, min: fmtNis(winner.min_order_nis) })
          : t("heroBestComplete", { title }))
        : t("heroBestAvailable", { title, matched: winner.matchedCount, total: totalActive, missing: winner.missingCount });

      html += `
        <div class="spotlight${isProduce ? " produce" : ""}${isPartialHero ? " partial-warn" : ""}" style="margin-bottom:0.85rem;">
          <div class="spotlight-top">
            <div>
              <span class="winner-tag">${esc(heroTag)}</span>
              <h3 style="margin-top:0.35rem;" dir="auto">${esc(winner.display_name)}</h3>
              ${!winner.isComplete ? `
                <div class="hero-missing-inline" dir="auto">
                  <span>${esc(t("missingLabel"))}</span>
                  ${winner.missingEntries.map(({ it, idx, sub }) => `
                    <span class="missing-chip">✕ ${esc(it.query)}</span>
                    ${sub ? `<button type="button" class="inline-swap-btn" data-basket-swap="${esc(sectionKey)}" data-chain="${esc(winner.chain)}" data-item-idx="${idx}">${esc(t("btnSwapInline", { name: sub.name.slice(0, 26), price: fmtNis(sub.price_nis) }))}</button>` : ""}
                    <button type="button" class="inline-action-btn" data-basket-skip="${esc(sectionKey)}" data-item-idx="${idx}">${esc(t("btnSkip"))}</button>
                  `).join("")}
                </div>
              ` : ""}
            </div>
            <div style="text-align:end;">
              <div class="big-price">${nisIso(winner.isComplete ? (winner.effComparable ?? winner.checkoutTotal) : winner.checkoutTotal)}</div>
              <div class="price-sub">
                ${winner.isComplete
                  ? `${esc(t("netEffectiveTotal"))}${winner.acceptedSwapCount ? esc(t("swapsCountNote", { n: winner.acceptedSwapCount })) : ""}`
                  : esc(t("partialItemsOnly", { matched: winner.matchedCount, total: totalActive, est: fmtNis(winner.effComparable) }))}
              </div>
            </div>
          </div>
          <div class="badges-row">
            <span class="badge ${winner.isComplete ? "badge-double" : "badge-warn"}">${esc(t("badgeMatched", { matched: winner.matchedCount, total: totalActive, swapped: winner.acceptedSwapCount ? t("badgeSwappedSuffix", { n: winner.acceptedSwapCount }) : "" }))}</span>
            <span class="badge">${esc(t("badgeSubtotal", { amount: fmtNis(winner.subtotalR) }))}</span>
            ${winner.effFee != null ? `<span class="badge">${esc(t("badgeDelivery", { amount: winner.effFee === 0 ? t("freeLabel") : fmtNis(winner.effFee) }))}</span>` : ""}
            ${winner.meetsMin === false && winner.min_order_nis ? `<span class="badge badge-warn">${esc(t("badgeBelowMinGap", { min: fmtNis(winner.min_order_nis), gap: fmtNis(winner.minGap) }))}</span>` : ""}
            ${winner.clubDisc > 0 ? `<span class="badge badge-blue">${esc(t("badgeClubDisc", { amount: fmtNis(winner.clubDisc), club: winner.best_club_name ? ` (${winner.best_club_name})` : "" }))}</span>` : ""}
            ${winner.authenticated ? `<span class="badge badge-double">${esc(t("badgeApiCartReady"))}</span>` : `<span class="badge">${esc(t("badgeBrowserHandoff"))}</span>`}
          </div>
          <div>
            <button type="button" class="btn btn-primary btn-sm fill-chain-btn" data-basket-type="${esc(sectionKey)}" data-chain="${esc(winner.chain)}">
              ${esc(t("btnFillChainCart", { name: winner.display_name, n: winner.matchedCount }))}
            </button>
          </div>
        </div>
      `;
    }

    if (savingsTip) {
      const c = savingsTip.chain;
      const namesHtml = `<em>${esc(savingsTip.missingNames.join(", "))}</em>`;
      html += `
        <div class="savings-tip-banner" dir="auto">
          <div>
            💡 <strong>${esc(t("worthKnowing"))}</strong> <strong>${esc(c.display_name)}</strong>
            <strong>${esc(t("cheaperBy", { diff: fmtNis(savingsTip.diff) }))}</strong>
            ${savingsTip.canCompleteWithSwaps
              ? t("ifAcceptSwaps", { n: c.availableSwapCount, names: namesHtml })
              : t("ifSkipItems", { names: namesHtml })}
          </div>
          ${savingsTip.canCompleteWithSwaps ? `
            <button type="button" class="inline-swap-btn" data-basket-swap-all="${esc(sectionKey)}" data-chain="${esc(c.chain)}">
              ${esc(t("btnAcceptSwapsFor", { n: c.availableSwapCount, name: c.display_name }))}
            </button>
          ` : ""}
        </div>
      `;
    }

    const renderChainRow = (s, isWinner, isPartial) => {
      const clubHtml = s.clubDisc > 0
        ? `${nisIso(s.clubDisc, "-")} ${s.best_club_name ? `(${esc(s.best_club_name)})` : ""}`
        : s.best_club_discount_pct
          ? `${ltr(`${esc(s.best_club_discount_pct)}%`)} ${s.best_club_name ? `(${esc(s.best_club_name)})` : ""}`
          : "—";
      const missTxt = s.missingEntries.length
        ? `<div class="item-missing" dir="auto">${esc(t("missingLabel"))} ${esc(s.missingEntries.slice(0, 2).map((e) => e.it.query).join(", "))}${s.missingEntries.length > 2 ? ` ${ltr(`+${s.missingEntries.length - 2}`)}` : ""}</div>`
        : `<div style="color:var(--green);font-size:0.74rem;">${esc(t("allFoundCheck", { n: totalActive, swapped: s.acceptedSwapCount ? t("swappedShort", { n: s.acceptedSwapCount }) : "" }))}</div>`;
      return `
        <tr class="${isWinner ? "winner-row" : ""}${isPartial ? " partial-store-row" : ""}">
          <td>
            <strong dir="auto">${esc(s.display_name)}</strong>
            <div class="badges-row" style="margin-top:0.2rem;">
              ${s.authenticated ? `<span class="badge badge-double">${esc(t("badgeAuthed"))}</span>` : ""}
              ${s.availableSwapCount > 0 ? `<button type="button" class="inline-swap-btn" data-basket-swap-all="${esc(sectionKey)}" data-chain="${esc(s.chain)}">${esc(t("btnSwapsAvail", { n: s.availableSwapCount }))}</button>` : ""}
              ${s.meetsMin === false && s.min_order_nis ? `<span class="badge ${s.unreachableMin ? "badge-err" : "badge-warn"}">${esc(t("badgeMinGapShort", { min: fmtNis(s.min_order_nis), gap: fmtNis(s.minGap) }))}</span>` : ""}
            </div>
          </td>
          <td>
            <strong>${ltr(`${s.matchedCount}/${totalActive}`)}</strong>
            ${missTxt}
          </td>
          <td>${s.matchedCount > 0 ? nisIso(s.subtotalR) : "—"}</td>
          <td>${s.effFee != null ? (s.effFee === 0 ? esc(t("freeLabel")) : nisIso(s.effFee)) : "—"}</td>
          <td>${clubHtml}</td>
          <td style="white-space:nowrap;">
            ${s.matchedCount > 0 ? (
              s.isComplete
                ? `<strong style="color:var(--green);">${nisIso(s.effComparable ?? s.checkoutTotal)}</strong>`
                : `<strong style="color:var(--text);">${nisIso(s.checkoutTotal)}</strong>
                   <div class="price-partial-note">${esc(t("partialItemsOnlyShort", { matched: s.matchedCount, total: totalActive }))}</div>
                   ${s.effComparable != null ? `<div class="price-imputed-note">${esc(t("estFullNote", { est: fmtNis(s.effComparable) }))}</div>` : ""}`
            ) : `<span class="muted">—</span>`}
          </td>
          <td>
            ${s.matchedCount > 0
              ? `<button type="button" class="btn btn-ghost btn-sm fill-chain-btn" data-basket-type="${esc(sectionKey)}" data-chain="${esc(s.chain)}">${esc(t("btnFillCart"))}</button>`
              : `<span class="muted">—</span>`}
          </td>
        </tr>
      `;
    };

    html += `
      <div class="section-head">
        <h3>${esc(t("chainRankingTitle", { title, n: totalActive }))}</h3>
      </div>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>${esc(t("thChain"))}</th>
              <th>${esc(t("thCoverage"))}</th>
              <th>${esc(t("thSubtotal"))}</th>
              <th>${esc(t("thDelivery"))}</th>
              <th>${esc(t("thClubDiscount"))}</th>
              <th>${esc(t("thTotal"))}</th>
              <th>${esc(t("thAction"))}</th>
            </tr>
          </thead>
          <tbody>
            ${completeList.length ? `
              <tr class="group-divider-row group-divider-complete">
                <td colspan="7">${esc(t("dividerCompleteChains", { items: totalActive, stores: completeList.length }))}</td>
              </tr>
              ${completeList.map((s) => renderChainRow(s, winner && s.chain === winner.chain, false)).join("")}
            ` : ""}
            ${partialList.length ? `
              <tr class="group-divider-row group-divider-partial">
                <td colspan="7">${esc(t("dividerPartialChains", { stores: partialList.length }))}</td>
              </tr>
              ${partialList.map((s) => renderChainRow(s, winner && s.chain === winner.chain, true)).join("")}
            ` : ""}
            ${zeroList.length ? zeroList.map((s) => renderChainRow(s, false, true)).join("") : ""}
          </tbody>
        </table>
      </div>
    `;

    if (topChains.length && activeEntries.length) {
      html += `
        <div class="section-head" style="margin-top:1.1rem;">
          <h3>${esc(t("itemBreakdownTitle", { title, n: topChains.length }))}</h3>
        </div>
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th>${esc(t("thItem"))}</th>
                ${topChains.map((c) => `<th>${esc(c.display_name)} <span class="muted" style="font-weight:400;">${ltr(`(${c.matchedCount}/${totalActive})`)}</span></th>`).join("")}
              </tr>
            </thead>
            <tbody>
              ${activeEntries.map(({ it, idx }) => {
                const anyMissingInTop = topChains.some((c) => !(it.matches || {})[c.chain] && !swaps.has(`${c.chain}::${idx}`));
                const availNames = itemMeta.get(idx)?.availChains || [];
                return `
                  <tr>
                    <td dir="auto">
                      <div>
                        <strong>${esc(it.query)}</strong>
                        ${it.quantity !== 1 ? `<span class="badge">${ltr(`x${it.quantity}`)}</span>` : ""}
                      </div>
                      ${anyMissingInTop ? `
                        <div style="margin-top:0.25rem;display:flex;align-items:center;gap:0.35rem;flex-wrap:wrap;">
                          <button type="button" class="inline-action-btn" data-basket-skip="${esc(sectionKey)}" data-item-idx="${idx}" title="${esc(t("skipTooltip"))}">${esc(t("btnSkipX"))}</button>
                          ${availNames.length
                            ? `<span class="missing-item-avail">${esc(t("inStockAt", { chains: availNames.slice(0, 3).join(", ") }))}${availNames.length > 3 ? ` ${ltr(`+${availNames.length - 3}`)}` : ""}</span>`
                            : `<span class="missing-item-avail" style="color:var(--red-text);">${esc(t("notFoundAnyChain"))}</span>`}
                        </div>
                      ` : ""}
                      ${it.dietary_warning ? `<div class="item-missing">⚠ ${esc(it.dietary_warning)}</div>` : ""}
                    </td>
                    ${topChains.map((c) => {
                      const exact = (it.matches || {})[c.chain];
                      const subOpts = getSubOptions(it, c.chain);
                      const swapKey = `${c.chain}::${idx}`;
                      const chosenSwap = !exact ? (swaps.get(swapKey) || null) : null;
                      const isSwapped = Boolean(chosenSwap);
                      const m = exact || chosenSwap;
                      if (!m) {
                        return `
                          <td dir="auto">
                            <span class="item-missing">${esc(t("missingCell"))}</span>
                            ${subOpts.length ? `
                              <div class="matrix-swap-box">
                                <div class="similar-label">${esc(t("similarInStock"))}</div>
                                ${subOpts.slice(0, 2).map((sub, optIdx) => `
                                  <div style="margin-top:0.25rem;padding-top:${optIdx ? "0.25rem" : "0"};${optIdx ? "border-top:1px dashed rgba(79,156,255,0.25);" : ""}">
                                    <div style="color:var(--text);font-weight:500;">⇄ ${esc(sub.name)}</div>
                                    <div style="display:flex;align-items:center;justify-content:space-between;gap:0.35rem;margin-top:0.15rem;">
                                      <span class="muted">${nisIso(sub.price_nis)}</span>
                                      <button type="button" class="inline-swap-btn" data-basket-swap="${esc(sectionKey)}" data-chain="${esc(c.chain)}" data-item-idx="${idx}" data-sub-idx="${optIdx}">${esc(t("btnUse"))}</button>
                                    </div>
                                  </div>
                                `).join("")}
                              </div>
                            ` : ""}
                          </td>
                        `;
                      }
                      return `
                        <td dir="auto" class="${isSwapped ? "swap-accepted-row" : ""}">
                          <div class="item-cell-name">
                            ${isSwapped ? `<span class="badge badge-blue">${esc(t("badgeSwap"))}</span> ` : ""}
                            ${m.product_url ? `<a href="${esc(m.product_url)}" target="_blank" rel="noopener" style="color:inherit;text-decoration:none;">${esc(m.name)} ↗</a>` : esc(m.name)}
                          </div>
                          <div class="item-cell-price">${nisIso(m.price_nis)} ${m.from_memory ? `<span class="badge badge-blue">${esc(t("badgeMem"))}</span>` : ""}</div>
                          ${m.unit_price_nis != null ? `<div class="item-cell-unit">${nisIso(m.unit_price_nis)} / ${esc(fmtUnitBase(m.unit_price_base))}</div>` : ""}
                          ${isSwapped ? `<button type="button" class="inline-action-btn" style="margin-top:0.25rem;" data-basket-swap="${esc(sectionKey)}" data-chain="${esc(c.chain)}" data-item-idx="${idx}">${esc(t("btnUndoSwap"))}</button>` : ""}
                        </td>
                      `;
                    }).join("")}
                  </tr>
                `;
              }).join("")}
            </tbody>
          </table>
        </div>
      `;
    }

    return html;
  }

  function renderBasketResolution(data) {
    const container = $("#basketResults");
    const parts = [];

    if (data.fold_suggestion) {
      parts.push(`<div class="banner banner-info"><strong>${esc(t("tipLabel"))}</strong> ${esc(data.fold_suggestion)}</div>`);
    }
    if (data.notes?.length) {
      parts.push(`<div class="banner banner-info">${data.notes.map(esc).join(" · ")}</div>`);
    }

    if (data.split_produce) {
      if (data.supermarket_basket) {
        parts.push(renderSingleBasketSection(data.supermarket_basket, t("sectionSupermarket"), false, "supermarket"));
      }
      if (data.produce_basket) {
        parts.push(`<div style="margin-top:2rem;">${renderSingleBasketSection(data.produce_basket, t("sectionProduce"), true, "produce")}</div>`);
      }
    } else {
      parts.push(renderSingleBasketSection(data, t("sectionSingle"), false, "single"));
    }

    container.innerHTML = parts.join("") || `<div class="empty-state"><p>${esc(t("noChainMatches"))}</p></div>`;
  }

  function renderSuperMcpResults(data) {
    const container = $("#basketResults");
    if (!data.ok || !(data.plans || []).length) {
      container.innerHTML = `<div class="empty-state"><div class="empty-icon">🤷</div><h2>${esc(t("noSupermcpTitle"))}</h2><p>${esc(data.error || t("noSupermcpDesc"))}</p></div>`;
      return;
    }

    const plans = (data.plans || []).map((p) => {
      const req = Number(p.requested_lines ?? data.item_count ?? 0);
      const priced = Number(p.priced_lines ?? p.matched_items ?? 0);
      const missArr = p.missing_items || [];
      const missCnt = Number(p.missing_count ?? Math.max(0, req - priced, missArr.length));
      const isComplete = Boolean(p.is_complete ?? (missCnt === 0 && priced > 0));
      const name = p.chain_name || p.store_name || p.canonical_chain || p.service_slug || t("thStore");
      const net = p.net_after_club_nis ?? p.delivered_comparable_total_nis ?? p.items_subtotal_nis;
      const checkout = p.items_subtotal_nis != null
        ? round2(Math.max(0, Number(p.items_subtotal_nis) + Number(p.delivery_fee_nis || 0) + Number(p.service_fee_nis || 0) - Number(p.best_club_discount_nis || 0)))
        : net;
      const minOrd = p.minimum_order_nis;
      const meetsMin = p.meets_minimum;
      const minGap = (meetsMin === false && minOrd != null && p.items_subtotal_nis != null)
        ? round2(Math.max(0, Number(minOrd) - Number(p.items_subtotal_nis)))
        : 0;
      return { ...p, _req: req, _priced: priced, _missArr: missArr, _missCnt: missCnt, _isComplete: isComplete, _name: name, _net: net, _checkout: checkout, _minOrd: minOrd, _meetsMin: meetsMin, _minGap: minGap };
    });

    const completePlans = plans.filter((p) => p._isComplete);
    const partialPlans = plans.filter((p) => !p._isComplete);
    const winner = plans[0];
    const isPartialHero = !winner._isComplete || winner._meetsMin === false;
    const heroTag = winner._isComplete
      ? t("supermcpHeroComplete")
      : t("supermcpHeroPartial", { priced: winner._priced, req: winner._req, miss: winner._missCnt });

    const renderPlanRow = (p, isWinner, isPartial) => {
      const missing = p._missArr.join(", ");
      return `
        <tr class="${isWinner ? "winner-row" : ""}${isPartial ? " partial-store-row" : ""}">
          <td dir="auto">
            <strong>${p.handoff_url ? `<a href="${esc(p.handoff_url)}" target="_blank" rel="noopener" style="color:inherit;text-decoration:none;">${esc(p._name)} ↗</a>` : esc(p._name)}</strong>
            <div class="badges-row" style="margin-top:0.2rem;">
              ${p.promo_count > 0 ? `<span class="badge badge-purple">${esc(t("badgePromos", { n: p.promo_count, save: p.promo_savings_nis > 0 ? ` -${fmtNis(p.promo_savings_nis)}` : "" }))}</span>` : ""}
              ${p._meetsMin === false && p._minOrd ? `<span class="badge badge-warn">${esc(p._minGap > 0 ? t("badgeMinGapShort", { min: fmtNis(p._minOrd), gap: fmtNis(p._minGap) }) : t("badgeMinShort", { min: fmtNis(p._minOrd) }))}</span>` : ""}
            </div>
          </td>
          <td>
            <strong>${ltr(`${p._priced}/${p._req}`)}</strong>
            ${p._missCnt > 0 ? `<div class="item-missing">${esc(t("missingShortCount", { n: p._missCnt }))}</div>` : `<div style="color:var(--green);font-size:0.74rem;">${esc(t("allFoundSimple"))}</div>`}
          </td>
          <td>${nisIso(p.items_subtotal_nis ?? p.items_comparable_subtotal_nis)}</td>
          <td>${p.delivery_fee_nis != null ? nisIso(p.delivery_fee_nis) : "—"}</td>
          <td>${p.best_club_discount_nis ? `${nisIso(p.best_club_discount_nis, "-")} ${p.best_club_name ? `(${esc(p.best_club_name)})` : ""}` : "—"}</td>
          <td style="white-space:nowrap;">
            ${p._isComplete
              ? `<strong style="color:var(--green);">${nisIso(p._net)}</strong>`
              : `<strong style="color:var(--text);">${nisIso(p._checkout)}</strong>
                 <div class="price-partial-note">${esc(t("partialItemsOnlyShort", { matched: p._priced, total: p._req }))}</div>
                 ${p._net != null && p._net !== p._checkout ? `<div class="price-imputed-note">${esc(t("estFullNote", { est: fmtNis(p._net) }))}</div>` : ""}`}
          </td>
          <td dir="auto" class="muted" style="max-width:220px;">${esc(missing || "—")}</td>
        </tr>
      `;
    };

    const html = `
      <div class="spotlight${isPartialHero ? " partial-warn" : ""}" style="margin-bottom:1.25rem;">
        <div class="spotlight-top">
          <div>
            <span class="winner-tag">${esc(heroTag)}</span>
            <h3 style="margin-top:0.35rem;" dir="auto">${esc(winner._name)}</h3>
            ${!winner._isComplete && winner._missArr.length ? `
              <div class="hero-missing-inline" dir="auto">
                <span>${esc(t("missingLabel"))}</span>
                ${winner._missArr.slice(0, 4).map((m) => `<span class="missing-chip">✕ ${esc(m)}</span>`).join("")}
              </div>
            ` : ""}
          </div>
          <div style="text-align:end;">
            <div class="big-price">${nisIso(winner._isComplete ? winner._net : winner._checkout)}</div>
            <div class="price-sub">
              ${winner._isComplete
                ? `${esc(t("deliveredLabel"))}${winner.net_after_club_nis ? esc(t("afterClubSuffix")) : ""}`
                : esc(t("partialItemsOnly", { matched: winner._priced, total: winner._req, est: fmtNis(winner._net) }))}
            </div>
          </div>
        </div>
        <div class="badges-row">
          <span class="badge ${winner._isComplete ? "badge-double" : "badge-warn"}">${esc(t("badgeMatched", { matched: winner._priced, total: winner._req, swapped: "" }))}</span>
          ${winner.delivery_fee_nis != null ? `<span class="badge">${esc(t("badgeDelivery", { amount: fmtNis(winner.delivery_fee_nis) }))}</span>` : ""}
          ${winner.promo_savings_nis > 0 ? `<span class="badge badge-purple">${esc(t("badgePromos", { n: winner.promo_count || 1, save: ` -${fmtNis(winner.promo_savings_nis)}` }))}</span>` : ""}
          ${winner.best_club_discount_nis ? `<span class="badge badge-blue">${esc(t("badgeClubDisc", { amount: fmtNis(winner.best_club_discount_nis), club: winner.best_club_name ? ` (${winner.best_club_name})` : "" }))}</span>` : ""}
          ${winner._meetsMin === false && winner._minOrd ? `<span class="badge badge-warn">${esc(t("badgeMinShort", { min: fmtNis(winner._minOrd) }))}</span>` : ""}
        </div>
        ${winner.handoff_url ? `<div><a class="btn btn-primary btn-sm" href="${esc(winner.handoff_url)}" target="_blank" rel="noopener">${esc(t("btnOpenStoreNamed", { name: winner._name }))}</a></div>` : ""}
      </div>

      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>${esc(t("thStore"))}</th>
              <th>${esc(t("thCoverage"))}</th>
              <th>${esc(t("thItemsSubtotal"))}</th>
              <th>${esc(t("thDelivery"))}</th>
              <th>${esc(t("thClubDiscount"))}</th>
              <th>${esc(t("thNetDelivered"))}</th>
              <th>${esc(t("thMissing"))}</th>
            </tr>
          </thead>
          <tbody>
            ${completePlans.length ? `
              <tr class="group-divider-row group-divider-complete">
                <td colspan="7">${esc(t("dividerCompleteStores", { items: winner._req, stores: completePlans.length }))}</td>
              </tr>
              ${completePlans.map((p) => renderPlanRow(p, p === winner, false)).join("")}
            ` : ""}
            ${partialPlans.length ? `
              <tr class="group-divider-row group-divider-partial">
                <td colspan="7">${esc(t("dividerPartialStores", { stores: partialPlans.length }))}</td>
              </tr>
              ${partialPlans.map((p) => renderPlanRow(p, p === winner, true)).join("")}
            ` : ""}
          </tbody>
        </table>
      </div>
    `;
    container.innerHTML = html;
  }

  document.addEventListener("click", (e) => {
    const skipBtn = e.target.closest("[data-basket-skip]");
    if (skipBtn && state.lastBasketResolution) {
      const sk = skipBtn.dataset.basketSkip;
      const idx = Number(skipBtn.dataset.itemIdx);
      state.basketSkippedItems[sk]?.add(idx);
      renderBasketResolution(state.lastBasketResolution);
      return;
    }
    const restoreBtn = e.target.closest("[data-basket-restore]");
    if (restoreBtn && state.lastBasketResolution) {
      const sk = restoreBtn.dataset.basketRestore;
      const idx = Number(restoreBtn.dataset.itemIdx);
      state.basketSkippedItems[sk]?.delete(idx);
      renderBasketResolution(state.lastBasketResolution);
      return;
    }
    const restoreAllBtn = e.target.closest("[data-basket-restore-all]");
    if (restoreAllBtn && state.lastBasketResolution) {
      const sk = restoreAllBtn.dataset.basketRestoreAll;
      state.basketSkippedItems[sk]?.clear();
      renderBasketResolution(state.lastBasketResolution);
      return;
    }
    const swapBtn = e.target.closest("[data-basket-swap]");
    if (swapBtn && state.lastBasketResolution) {
      const sk = swapBtn.dataset.basketSwap;
      const chain = swapBtn.dataset.chain;
      const idx = Number(swapBtn.dataset.itemIdx);
      const subIdx = Number(swapBtn.dataset.subIdx ?? 0);
      const map = state.basketAcceptedSwaps[sk];
      const key = `${chain}::${idx}`;
      if (map) {
        if (map.has(key)) {
          map.delete(key);
        } else {
          const basket = state.lastBasketResolution.split_produce
            ? (sk === "produce" ? state.lastBasketResolution.produce_basket : state.lastBasketResolution.supermarket_basket)
            : state.lastBasketResolution;
          const it = (basket?.items || [])[idx];
          const opts = getSubOptions(it, chain);
          if (opts[subIdx]) map.set(key, opts[subIdx]);
        }
      }
      renderBasketResolution(state.lastBasketResolution);
      return;
    }
    const swapAllBtn = e.target.closest("[data-basket-swap-all]");
    if (swapAllBtn && state.lastBasketResolution) {
      const sk = swapAllBtn.dataset.basketSwapAll;
      const chain = swapAllBtn.dataset.chain;
      const basket = state.lastBasketResolution.split_produce
        ? (sk === "produce" ? state.lastBasketResolution.produce_basket : state.lastBasketResolution.supermarket_basket)
        : state.lastBasketResolution;
      const map = state.basketAcceptedSwaps[sk];
      if (basket && map) {
        (basket.items || []).forEach((it, idx) => {
          const opts = getSubOptions(it, chain);
          if (!(it.matches || {})[chain] && opts[0]) {
            map.set(`${chain}::${idx}`, opts[0]);
          }
        });
      }
      renderBasketResolution(state.lastBasketResolution);
    }
  });

  // --- Cart Fill from Basket ---
  document.addEventListener("click", (e) => {
    const btn = e.target.closest(".fill-chain-btn");
    if (!btn) return;
    const chain = btn.dataset.chain;
    const basketType = btn.dataset.basketType;
    openFillCartModal(chain, basketType);
  });

  $("#fillModalClose").addEventListener("click", () => $("#fillModal").classList.add("hidden"));
  $("#fillModal").addEventListener("click", (e) => {
    if (e.target === $("#fillModal")) $("#fillModal").classList.add("hidden");
  });

  async function openFillCartModal(chain, basketType) {
    const data = state.lastBasketResolution;
    const basket = data?.split_produce
      ? (basketType === "produce" ? data.produce_basket : data.supermarket_basket)
      : data;
    if (!basket) return;

    const sectionKey = data?.split_produce ? (basketType === "produce" ? "produce" : "supermarket") : "single";
    const skipped = state.basketSkippedItems[sectionKey] || new Set();
    const swaps = state.basketAcceptedSwaps[sectionKey] || new Map();

    const items = [];
    (basket.items || []).forEach((it, idx) => {
      if (skipped.has(idx)) return;
      const exact = (it.matches || {})[chain];
      const m = exact || swaps.get(`${chain}::${idx}`) || null;
      if (m) {
        items.push({
          sku: m.sku,
          query: it.query,
          name: m.name,
          quantity: it.quantity || 1,
          unit: it.unit || "unit",
          selling_method: m.selling_method || "unit",
          unit_price_nis: m.price_nis,
        });
      }
    });
    if (!items.length) {
      showToast(t("toastNoMatchedToFill"), true);
      return;
    }

    const chainLabel = fmtChainName(chain);
    const modal = $("#fillModal");
    modal.classList.remove("hidden");
    $("#fillModalBadge").textContent = t("safeModeBadge");
    $("#fillModalTitle").textContent = t("fillingCartTitle", { name: chainLabel, n: items.length });
    $("#fillModalBody").innerHTML = `<div class="loading-state" style="border:none;background:transparent;"><div class="spinner"></div><p>${esc(t("syncingToStore", { n: items.length, chain: chainLabel }))}</p></div>`;
    $("#fillModalFoot").innerHTML = "";

    try {
      const res = await apiFetch("/api/cart/fill", {
        method: "POST",
        body: JSON.stringify({ chain, items, mode: "replace", save_to_memory: true }),
      });
      $("#fillModalTitle").textContent = `${res.display_name || chainLabel} — ${res.synced_to_store ? t("cartSynced") : t("browserHandoffReady")}`;
      const linesHtml = (res.lines || []).map((ln) => `
        <tr>
          <td dir="auto">${ln.product_url ? `<a href="${esc(ln.product_url)}" target="_blank" rel="noopener" style="color:var(--blue);">${esc(ln.name)} ↗</a>` : esc(ln.name)}</td>
          <td>${ltr(esc(ln.quantity))}</td>
          <td>${nisIso(ln.line_total_nis)}</td>
          <td><span class="badge ${ln.status === "added" ? "badge-double" : ln.status === "planned" ? "badge-blue" : "badge-warn"}">${esc(fmtStatus(ln.status))}</span></td>
        </tr>
      `).join("");

      $("#fillModalBody").innerHTML = `
        <div class="badges-row">
          <span class="badge badge-double">${esc(t("badgeSubtotal", { amount: fmtNis(res.estimated_subtotal_nis) }))}</span>
          <span class="badge">${esc(t("badgeMode", { mode: fmtMode(res.mode) }))}</span>
          ${res.failed_items?.length ? `<span class="badge badge-warn">${esc(t("badgeFailedCount", { n: res.failed_items.length }))}</span>` : ""}
        </div>
        ${res.warnings?.length ? `<div class="banner">${res.warnings.map(esc).join(" · ")}</div>` : ""}
        <div class="table-wrap">
          <table>
            <thead><tr><th>${esc(t("thProduct"))}</th><th>${esc(t("thQty"))}</th><th>${esc(t("thTotal"))}</th><th>${esc(t("thStatus"))}</th></tr></thead>
            <tbody>${linesHtml}</tbody>
          </table>
        </div>
        <p class="muted" style="font-size:0.8rem;margin:0;">${esc(res.safety_notice || "")}</p>
      `;
      $("#fillModalFoot").innerHTML = `
        <button type="button" class="btn btn-ghost" id="closeFillFoot">${esc(t("btnClose"))}</button>
        ${res.cart_url ? `<a class="btn btn-primary" href="${esc(res.cart_url)}" target="_blank" rel="noopener">${esc(t("btnOpenStoreCart"))}</a>` : ""}
      `;
      $("#closeFillFoot").addEventListener("click", () => modal.classList.add("hidden"));
      showToast(t("toastCartPrepared", { name: res.display_name || chainLabel }));
    } catch (err) {
      $("#fillModalTitle").textContent = t("cartFillErrorTitle");
      $("#fillModalBody").innerHTML = `<p class="muted">${esc(err.message)}</p>`;
      $("#fillModalFoot").innerHTML = `<button type="button" class="btn btn-ghost" id="closeFillErr">${esc(t("btnClose"))}</button>`;
      $("#closeFillErr").addEventListener("click", () => modal.classList.add("hidden"));
    }
  }

  // --- Product Search Tab ---
  $$("#searchCatSeg .seg-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.searchCat = btn.dataset.cat;
      $$("#searchCatSeg .seg-btn").forEach((b) => b.classList.toggle("active", b === btn));
    });
  });

  $$("#searchSortSeg .seg-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.searchSort = btn.dataset.sort;
      $$("#searchSortSeg .seg-btn").forEach((b) => b.classList.toggle("active", b === btn));
      if (state.searchCat === "instant" && state.lastInstantSearchResults) {
        renderInstantSearchResults(state.lastInstantSearchResults);
      } else if (state.lastSearchResults) {
        renderSearchResults(state.lastSearchResults);
      }
    });
  });

  $("#searchForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const query = $("#searchQuery").value.trim();
    if (!query) return;
    const btn = $("#searchSubmitBtn");
    const container = $("#searchResults");
    btn.disabled = true;

    try {
      if (state.searchCat === "instant") {
        const city = $("#instantCity")?.value || "תל אביב";
        renderLoading(container, t("loadingSearchInstant", { q: query, city }));
        const qs = new URLSearchParams({ query, city, max_wolt_venues: "6", limit: "4" });
        const brand = $("#searchBrand").value.trim();
        if (brand) qs.set("preferred_brand", brand);
        if (state.instantCustomLat != null && state.instantCustomLon != null) {
          qs.set("lat", String(state.instantCustomLat));
          qs.set("lon", String(state.instantCustomLon));
        }
        const data = await apiFetch(`/api/instant/search?${qs.toString()}`);
        state.lastInstantSearchResults = data;
        renderInstantSearchResults(data);
      } else {
        renderLoading(container, t("loadingSearchChains", { q: query }));
        const qs = new URLSearchParams({ query, category: state.searchCat, limit: "6" });
        const brand = $("#searchBrand").value.trim();
        const barcode = $("#searchBarcode").value.trim();
        if (brand) qs.set("preferred_brand", brand);
        if (barcode) qs.set("barcode", barcode);

        const data = await apiFetch(`/api/search?${qs.toString()}`);
        state.lastSearchResults = data;
        renderSearchResults(data);
      }
    } catch (err) {
      renderError(container, err);
    } finally {
      btn.disabled = false;
    }
  });

  function platformBadgeHtml(platform, label) {
    const txt = fmtPlatformLabel(platform, label);
    if (platform === "wolt") return `<span class="badge badge-wolt">${esc(txt)}</span>`;
    if (platform === "yango_deli") return `<span class="badge badge-yango">${esc(txt)}</span>`;
    return `<span class="badge badge-direct">${esc(txt)}</span>`;
  }

  function renderInstantSearchResults(data) {
    const container = $("#searchResults");
    const matches = (data.matches || []).slice();
    if (!matches.length) {
      container.innerHTML = `<div class="empty-state"><div class="empty-icon">⚡</div><h2>${esc(t("noInstantMatches", { q: data.query }))}</h2></div>`;
      return;
    }

    const byVenue = new Map();
    for (const m of matches) {
      if (!byVenue.has(m.venue_id)) byVenue.set(m.venue_id, []);
      byVenue.get(m.venue_id).push(m);
    }

    if (state.searchSort === "price") {
      matches.sort((a, b) => (a.price_nis ?? 9999) - (b.price_nis ?? 9999));
      const bestPrice = matches[0]?.price_nis;
      container.innerHTML = `
        <div class="section-head">
          <h3>${esc(t("instantSearchFoundHead", { venues: byVenue.size, items: matches.length, city: data.city }))}</h3>
        </div>
        <div class="table-wrap">
          <table>
            <thead><tr><th>${esc(t("thStore"))}</th><th>${esc(t("thProduct"))}</th><th>${esc(t("thEta"))}</th><th>${esc(t("thPrice"))}</th></tr></thead>
            <tbody>
              ${matches.map((p) => `
                <tr class="${p.price_nis === bestPrice ? "winner-row" : ""}">
                  <td>
                    <div dir="auto"><strong>${esc(p.venue_name)}</strong></div>
                    ${platformBadgeHtml(p.platform, p.platform_label)}
                  </td>
                  <td dir="auto">
                    <div class="found-row-main">
                      ${p.image_url ? `<img class="found-thumb" src="${esc(p.image_url)}" alt="" loading="lazy" onerror="this.style.display='none'" />` : ""}
                      <div>
                        ${p.product_url
                          ? `<a class="found-row-title" href="${esc(p.product_url)}" target="_blank" rel="noopener">${esc(p.name)} ↗</a>`
                          : `<strong>${esc(p.name)}</strong>`}
                        <div class="found-row-sub">
                          ${p.unit_info ? esc(p.unit_info) : ""}
                          ${p.unit_price_nis != null ? ` · ${nisIso(p.unit_price_nis)} / ${esc(fmtUnitBase(p.unit_price_base))}` : ""}
                          ${p.discount_label ? ` · <span style="color:var(--yango-text);">${esc(p.discount_label)}</span>` : ""}
                        </div>
                      </div>
                    </div>
                  </td>
                  <td><span class="badge badge-eta">⚡ ${esc(p.eta_label || "—")}</span></td>
                  <td style="white-space:nowrap;">
                    <strong style="color:var(--green);">${nisIso(p.price_nis)}</strong>
                    ${p.original_price_nis ? `<span class="strike-price">${nisIso(p.original_price_nis)}</span>` : ""}
                  </td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      `;
    } else {
      container.innerHTML = Array.from(byVenue.values()).map((arr) => `
        <div class="section-head"><h3 dir="auto">${esc(arr[0].venue_name)} <span class="badge badge-eta">⚡ ${esc(arr[0].eta_label || "—")}</span></h3></div>
        <div class="table-wrap" style="margin-bottom:0.85rem;">
          <table>
            <tbody>
              ${arr.map((p) => `
                <tr>
                  <td dir="auto">
                    ${p.product_url ? `<a class="found-row-title" href="${esc(p.product_url)}" target="_blank" rel="noopener">${esc(p.name)} ↗</a>` : esc(p.name)}
                    ${p.unit_info ? `<span class="muted" style="font-size:0.76rem;"> (${esc(p.unit_info)})</span>` : ""}
                  </td>
                  <td style="text-align:end;white-space:nowrap;"><strong style="color:var(--green);">${nisIso(p.price_nis)}</strong></td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      `).join("");
    }
  }

  function renderSearchResults(data) {
    const container = $("#searchResults");
    const resultsMap = data.results || {};
    const flat = [];
    for (const [chain, items] of Object.entries(resultsMap)) {
      for (const it of items) flat.push({ ...it, _chain: chain });
    }
    if (!flat.length) {
      container.innerHTML = `<div class="empty-state"><div class="empty-icon">🔍</div><h2>${esc(t("noProductMatches", { q: data.query }))}</h2></div>`;
      return;
    }

    if (state.searchSort === "price") {
      flat.sort((a, b) => (a.price_nis ?? 9999) - (b.price_nis ?? 9999));
      container.innerHTML = `
        <div class="section-head"><h3>${esc(t("searchMatchesCheapest", { n: flat.length }))}</h3></div>
        <div class="deals-grid">
          ${flat.map((p) => `
            <article class="card-box">
              <div class="card-top">
                <span class="badge badge-blue">${esc(fmtChainName(p._chain))}</span>
                <span class="price-tag">${nisIso(p.price_nis)}</span>
              </div>
              <strong dir="auto">${esc(p.name)}</strong>
              <div class="badges-row">
                ${p.unit_price_nis != null ? `<span class="badge">${nisIso(p.unit_price_nis)} / ${esc(fmtUnitBase(p.unit_price_base))}</span>` : ""}
                ${p.brand ? `<span class="badge" dir="auto">${esc(p.brand)}</span>` : ""}
                ${p.barcode ? `<span class="badge ltr-iso" dir="ltr">${esc(p.barcode)}</span>` : ""}
              </div>
              <div class="basket-quick-btns" style="margin-top:auto;padding-top:0.4rem;">
                <button type="button" class="btn btn-primary btn-sm add-search-result-btn" data-sr-name="${esc(p.name)}" data-sr-bc="${esc(p.barcode || "")}" data-sr-brand="${esc(p.brand || "")}">${esc(t("btnAddToList"))}</button>
                ${p.product_url ? `<a class="btn btn-ghost btn-sm" href="${esc(p.product_url)}" target="_blank" rel="noopener">${esc(t("btnView"))}</a>` : ""}
              </div>
            </article>
          `).join("")}
        </div>
      `;
    } else {
      const blocks = Object.entries(resultsMap)
        .filter(([, arr]) => arr.length > 0)
        .map(([chain, arr]) => `
          <div class="section-head"><h3>${esc(fmtChainName(chain))} (${arr.length})</h3></div>
          <div class="deals-grid">
            ${arr.map((p) => `
              <article class="card-box">
                <div class="card-top">
                  <strong dir="auto">${esc(p.name)}</strong>
                  <span class="price-tag">${nisIso(p.price_nis)}</span>
                </div>
                <div class="badges-row">
                  ${p.unit_price_nis != null ? `<span class="badge">${nisIso(p.unit_price_nis)} / ${esc(fmtUnitBase(p.unit_price_base))}</span>` : ""}
                  ${p.brand ? `<span class="badge" dir="auto">${esc(p.brand)}</span>` : ""}
                </div>
                ${p.product_url ? `<div><a class="btn btn-ghost btn-sm" href="${esc(p.product_url)}" target="_blank" rel="noopener">${esc(t("btnViewProduct"))}</a></div>` : ""}
              </article>
            `).join("")}
          </div>
        `).join("");
      container.innerHTML = blocks;
    }
  }

  // --- Live Carts Tab ---
  $$("#cartChainChips .chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      state.selectedCartChain = chip.dataset.chain;
      $$("#cartChainChips .chip").forEach((c) => c.classList.toggle("active", c === chip));
    });
  });

  function renderLiveCart(chain, data) {
    const container = $("#cartResults");
    const chainLabel = fmtChainName(chain);
    const items = data.items || [];
    if (!items.length) {
      container.innerHTML = `
        <div class="empty-state">
          <div class="empty-icon">🛒</div>
          <h2>${esc(t("cartEmptyOrExpired", { chain: chainLabel }))}</h2>
          <p>${esc(data.message || t("cartNoItemsReturned"))}</p>
          ${data.cart_url ? `<p style="margin-top:0.85rem;"><a class="btn btn-primary btn-sm" href="${esc(data.cart_url)}" target="_blank" rel="noopener">${esc(t("btnOpenChainCart", { chain: chainLabel }))}</a></p>` : ""}
        </div>
      `;
      return;
    }
    container.innerHTML = `
      <div class="spotlight" style="margin-bottom:1rem;">
        <div class="spotlight-top">
          <div>
            <span class="winner-tag">${esc(t("liveCartTag", { chain: chainLabel }))}</span>
            <h3 style="margin-top:0.35rem;">${esc(t("cartItemsCount", { n: items.length }))}</h3>
          </div>
          <div style="text-align:end;">
            <div class="big-price">${nisIso(data.official_total_with_delivery_nis ?? data.subtotal_nis ?? data.estimated_subtotal_nis)}</div>
            <div class="price-sub">${data.total_savings_nis ? esc(t("cartSavings", { amount: fmtNis(data.total_savings_nis) })) : esc(t("cartTotalSub"))}</div>
          </div>
        </div>
        ${data.cart_url ? `<div><a class="btn btn-primary btn-sm" href="${esc(data.cart_url)}" target="_blank" rel="noopener">${esc(t("btnOpenStoreCart"))}</a></div>` : ""}
      </div>
      <div class="table-wrap">
        <table>
          <thead><tr><th>${esc(t("thProduct"))}</th><th>${esc(t("thQty"))}</th><th>${esc(t("thPrice"))}</th></tr></thead>
          <tbody>
            ${items.map((it) => `
              <tr>
                <td dir="auto"><strong>${esc(it.name || it.sku)}</strong></td>
                <td>${ltr(esc(it.quantity ?? 1))}</td>
                <td>${nisIso(it.net_total_nis ?? it.line_total_nis ?? it.price_nis)}</td>
              </tr>
            `).join("")}
          </tbody>
        </table>
      </div>
    `;
  }

  $("#inspectCartBtn").addEventListener("click", async () => {
    const chain = state.selectedCartChain;
    const chainLabel = fmtChainName(chain);
    const container = $("#cartResults");
    renderLoading(container, t("loadingLiveCart", { chain: chainLabel }));
    try {
      const data = await apiFetch(`/api/cart/${encodeURIComponent(chain)}`);
      state.lastLiveCart = { chain, data };
      renderLiveCart(chain, data);
    } catch (err) {
      renderError(container, err);
    }
  });

  $("#clearLiveCartBtn").addEventListener("click", async () => {
    const chain = state.selectedCartChain;
    const chainLabel = fmtChainName(chain);
    if (!confirm(t("confirmClearCart", { chain: chainLabel }))) return;
    try {
      await apiFetch(`/api/cart/${encodeURIComponent(chain)}`, { method: "DELETE" });
      state.lastLiveCart = null;
      showToast(t("toastCartCleared", { chain: chainLabel }));
      $("#cartResults").innerHTML = `<div class="empty-state"><div class="empty-icon">✓</div><h2>${esc(t("cartClearedHeading", { chain: chainLabel }))}</h2></div>`;
    } catch (err) {
      showToast(t("toastCartClearErr", { err: err.message }), true);
    }
  });

  // --- Memory & History Tab ---
  $("#refreshMemoryBtn").addEventListener("click", () => loadMemory(true));
  $("#memorySearch").addEventListener("input", () => renderMemoryItems());

  async function loadMemory(force = false) {
    if (state.preferences && !force) return;
    try {
      state.preferences = await apiFetch("/api/preferences?limit=15");
      renderMemory();
    } catch (err) {
      showToast(t("toastLoadMemoryErr", { err: err.message }), true);
    }
  }

  function renderMemory() {
    const rules = state.preferences?.rules || {};
    $("#memoryRulesWrap").innerHTML = `
      <div class="rules-grid">
        ${Object.entries(rules).map(([k, v]) => `
          <div class="card-box">
            <span class="badge badge-blue">${esc(k)}</span>
            <div style="font-size:0.84rem;" dir="auto">${esc(typeof v === "object" ? (v.note || JSON.stringify(v)) : String(v))}</div>
          </div>
        `).join("")}
      </div>
    `;
    renderMemoryItems();

    const hist = state.preferences?.history || [];
    $("#memoryHistoryWrap").innerHTML = hist.length
      ? hist.map((h, idx) => `
          <article class="card-box">
            <div class="card-top">
              <strong>${esc(fmtChainName(h.chain))}</strong>
              <span class="price-tag">${nisIso(h.subtotal_nis)}</span>
            </div>
            <div class="badges-row">
              <span class="badge">${esc(t("cartItemsCount", { n: h.item_count }))}</span>
              <span class="badge">${esc(fmtMode(h.mode))}</span>
              <span class="badge">${esc(fmtDateTs(h.created_at))}</span>
            </div>
            <div style="margin-top:auto;padding-top:0.35rem;">
              <button type="button" class="btn btn-ghost btn-sm reuse-hist-btn" data-hist-idx="${idx}">${esc(t("btnReuseInBasket"))}</button>
            </div>
          </article>
        `).join("")
      : `<div class="empty-state"><p>${esc(t("noCartHistory"))}</p></div>`;

    $$(".reuse-hist-btn").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const h = hist[Number(btn.dataset.histIdx)];
        const lines = (h.items || []).map((it) => {
          const q = it.query || it.name || "";
          return it.quantity && it.quantity !== 1 ? `${q} x${it.quantity}` : q;
        }).filter(Boolean);
        await loadLinesViaCatalog(lines, { replace: true, label: fmtChainName(h.chain) });
        switchTab("basket");
      });
    });
  }

  function renderMemoryItems() {
    const q = ($("#memorySearch").value || "").trim().toLowerCase();
    const items = (state.preferences?.saved_items || []).filter((it) => {
      if (!q) return true;
      return `${it.query} ${it.preferred_brand || ""} ${it.notes || ""}`.toLowerCase().includes(q);
    });
    $("#memoryItemsWrap").innerHTML = items.length
      ? `<table>
          <thead><tr><th>${esc(t("thQuery"))}</th><th>${esc(t("thPrefBrand"))}</th><th>${esc(t("thMappedChains"))}</th><th>${esc(t("thUses"))}</th></tr></thead>
          <tbody>
            ${items.map((it) => {
              const skus = Object.entries(it.chain_skus || {}).map(([c, s]) => `${fmtChainName(c)}: ${s.name || s.sku}${s.price_nis ? ` (${fmtNis(s.price_nis)})` : ""}`).join(" · ");
              return `
                <tr>
                  <td dir="auto"><strong>${esc(it.query)}</strong></td>
                  <td dir="auto">${esc(it.preferred_brand || "—")}</td>
                  <td dir="auto" class="muted">${esc(skus || "—")}</td>
                  <td>${ltr(esc(it.use_count || 0))}</td>
                </tr>
              `;
            }).join("")}
          </tbody>
        </table>`
      : `<div class="empty-state"><p>${esc(t("noMatchingSavedItems"))}</p></div>`;
  }

  // --- Chains & Discounts Tab ---
  $("#refreshCatalogBtn").addEventListener("click", async () => {
    const btn = $("#refreshCatalogBtn");
    btn.disabled = true;
    btn.textContent = t("btnSyncingFeeds");
    try {
      const res = await apiFetch("/api/catalog/refresh", { method: "POST" });
      await loadCatalogStatus();
      showToast(t("toastCatalogRefreshed", {
        total: (res.total_products || 0).toLocaleString(),
        chains: res.chains_synced,
        sec: res.duration_seconds,
      }));
    } catch (err) {
      showToast(t("toastCatalogRefreshErr", { err: err.message }), true);
    } finally {
      btn.disabled = false;
      btn.textContent = t("btnRefreshCatalog");
    }
  });
  $("#refreshChainsBtn").addEventListener("click", () => loadChainsAndDiscounts(true));
  $("#refreshDiscountsBtn").addEventListener("click", async () => {
    const btn = $("#refreshDiscountsBtn");
    btn.disabled = true;
    btn.textContent = t("btnRefreshing");
    try {
      state.discounts = await apiFetch("/api/discounts/refresh?channel=online&amount_nis=350", { method: "POST" });
      updateHeaderStats();
      renderChains();
      showToast(t("toastDiscountsRefreshed"));
    } catch (err) {
      showToast(err.message, true);
    } finally {
      btn.disabled = false;
      btn.textContent = t("btnRefreshDiscounts");
    }
  });

  async function loadChainsAndDiscounts(force = false) {
    if (state.chainsStatus && !force) return;
    try {
      const [status, disc] = await Promise.all([
        apiFetch("/api/status"),
        apiFetch("/api/discounts?channel=online&amount_nis=350"),
      ]);
      state.chainsStatus = status;
      state.discounts = disc;
      updateHeaderStats();
      renderChains();
    } catch (err) {
      showToast(t("toastLoadChainsErr", { err: err.message }), true);
    }
  }

  function renderChains() {
    const chains = state.chainsStatus?.chains || [];
    const deals = state.discounts?.deals || {};

    const renderGroup = (list, heading) => `
      <div class="section-head"><h3>${esc(heading)} (${list.length})</h3></div>
      <div class="deals-grid">
        ${list.map((c) => {
          const d = deals[c.chain];
          return `
            <article class="card-box">
              <div class="card-top">
                <strong dir="auto">${esc(c.display_name)}</strong>
                <span class="badge ${c.authenticated ? "badge-double" : ""}">${esc(c.authenticated ? t("badgeAuthenticated") : t("badgeCatalogOnly"))}</span>
              </div>
              ${c.store_context ? `<div class="muted" style="font-size:0.8rem;" dir="auto">${esc(c.store_context)}</div>` : ""}
              <div class="badges-row">
                ${c.capabilities?.cart_api ? `<span class="badge badge-double">${esc(t("badgeApiCart"))}</span>` : `<span class="badge">${esc(t("badgeBrowserHandoff"))}</span>`}
                ${c.capabilities?.barcode_lookup ? `<span class="badge">${esc(t("badgeBarcode"))}</span>` : ""}
              </div>
              ${d ? `<div class="club-deal-box" dir="auto"><strong>${esc(d.club_name)}</strong>: ${d.discount_pct ? ltr(`${esc(d.discount_pct)}%`) : nisIso(d.discount_nis)} — ${esc(d.title)}</div>` : ""}
            </article>
          `;
        }).join("")}
      </div>
    `;

    const supers = chains.filter((c) => c.category !== "produce");
    const produce = chains.filter((c) => c.category === "produce");
    $("#chainsSupermarketWrap").innerHTML = renderGroup(supers, t("chainsGroupSupermarkets"));
    $("#chainsProduceWrap").innerHTML = renderGroup(produce, t("chainsGroupProduce"));
  }

  function updateHeaderStats() {
    const chains = state.chainsStatus?.chains || [];
    if (state.chainsStatus) {
      const authed = chains.filter((c) => c.authenticated).length;
      $("#statChains").textContent = t("statChainsCount", { n: chains.length });
      $("#statAuthed").textContent = t("statAuthedCount", { n: authed });
    } else {
      $("#statChains").textContent = t("statChainsLoading");
      $("#statAuthed").textContent = t("statAuthedLoading");
    }

    const woltDeal = state.discounts?.deals?.wolt_market;
    const hintEl = $("#instantVoucherHint");
    if (hintEl) {
      if (woltDeal && woltDeal.discount_nis > 0) {
        hintEl.textContent = t("woltVoucherHint", {
          club: woltDeal.club_name,
          amount: fmtNis(woltDeal.discount_nis),
        });
      } else {
        hintEl.textContent = "";
      }
    }
  }

  // =========================================================================
  // INSTANT GROCERIES DELIVERY MODE (Wolt + Yango Deli + Direct Express)
  // =========================================================================
  const INSTANT_PRESETS = {
    topup: [
      "חלב תנובה 3% 1 ליטר x2",
      "ביצים ארוזות L",
      "קוטג' תנובה 5%",
      "לחם אחיד פרוס",
      "גבינה צהובה עמק 28%",
      "עגבניות 1 ק\"ג",
      "מלפפונים 1 ק\"ג",
      "אבוקדו",
    ],
    weekend: [
      "חלב תנובה 3% 1 ליטר x2",
      "חומוס אחלה",
      "פיתות",
      "גבינה צהובה עמק 28%",
      "קוקה קולה 1.5 ליטר",
      "במבה 80 גרם",
      "בננות 1 ק\"ג",
      "גלידה",
    ],
  };

  function getSelectedCityDisplay() {
    const sel = $("#instantCity");
    if (!sel) return "תל אביב";
    const opt = sel.options[sel.selectedIndex];
    if (!opt) return sel.value;
    return state.lang === "he" ? (opt.dataset.he || opt.value) : (opt.dataset.en || opt.value);
  }

  $("#instantPresetTopup").addEventListener("click", () => loadLinesViaCatalog(INSTANT_PRESETS.topup, { replace: true, label: t("labelQuickTopup") }));
  $("#instantPresetWeekend").addEventListener("click", () => loadLinesViaCatalog(INSTANT_PRESETS.weekend, { replace: true, label: t("labelLateNight") }));
  $("#instantPresetFull").addEventListener("click", () => loadLinesViaCatalog(SAMPLE_LIST_LINES, { replace: true, label: t("labelFullBasket") }));
  $("#instantClearBtn").addEventListener("click", () => {
    state.shoppingList = [];
    saveShoppingList(state.shoppingList);
    renderShoppingLists();
    $("#instantCatalogInput").focus();
  });

  $("#instantLoadLastBtn").addEventListener("click", async () => {
    try {
      if (!state.preferences) await loadMemory();
      const hist = state.preferences?.history || [];
      if (!hist.length) {
        showToast(t("toastNoPastCart"), true);
        return;
      }
      const latest = hist[0];
      const lines = (latest.items || []).map((it) => {
        const q = it.query || it.name || "";
        return it.quantity && it.quantity !== 1 ? `${q} x${it.quantity}` : q;
      }).filter(Boolean);
      await loadLinesViaCatalog(lines, { replace: true, label: t("labelLastCart", { chain: fmtChainName(latest.chain) }) });
    } catch (err) {
      showToast(err.message, true);
    }
  });

  $("#instantQuickDemoBtn").addEventListener("click", async () => {
    await loadLinesViaCatalog(INSTANT_PRESETS.topup, { replace: true, label: t("labelQuickTopup") });
    $("#instantForm").requestSubmit();
  });

  $("#instantCity").addEventListener("change", () => {
    state.instantCustomLat = null;
    state.instantCustomLon = null;
    $("#instantCoordsLabel").classList.add("hidden");
    updateGeoButtonText();
    state.instantSelectedWoltSlugs.clear();
    updateVenuePickerToggleText();
    loadInstantVenues(true);
  });

  $("#instantGeoBtn").addEventListener("click", () => {
    if (!navigator.geolocation) {
      showToast(t("geoUnsupported"), true);
      return;
    }
    const btn = $("#instantGeoBtn");
    btn.disabled = true;
    btn.textContent = t("btnLocating");
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        state.instantCustomLat = Number(pos.coords.latitude.toFixed(5));
        state.instantCustomLon = Number(pos.coords.longitude.toFixed(5));
        const lbl = $("#instantCoordsLabel");
        lbl.textContent = `GPS: ${state.instantCustomLat}, ${state.instantCustomLon}`;
        lbl.classList.remove("hidden");
        state.instantSelectedWoltSlugs.clear();
        btn.disabled = false;
        updateGeoButtonText();
        updateVenuePickerToggleText();
        loadInstantVenues(true);
      },
      (err) => {
        btn.disabled = false;
        updateGeoButtonText();
        showToast(t("geoError", { err: err.message }), true);
      },
      { enableHighAccuracy: false, timeout: 8000 }
    );
  });

  $$("#instantPlatformChips .chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      const k = chip.dataset.plat;
      state.instantPlatforms[k] = !state.instantPlatforms[k];
      chip.classList.toggle("active", state.instantPlatforms[k]);
    });
  });

  $$("#instantSortSeg .seg-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.instantSort = btn.dataset.sort;
      $$("#instantSortSeg .seg-btn").forEach((b) => b.classList.toggle("active", b === btn));
      if (state.lastInstantResult) renderInstantComparison(state.lastInstantResult);
    });
  });

  $("#toggleVenuePickerBtn").addEventListener("click", () => {
    const wrap = $("#instantVenuePickerWrap");
    const isHidden = wrap.classList.toggle("hidden");
    updateVenuePickerToggleText();
    if (!isHidden && !state.instantVenuesData) loadInstantVenues();
  });

  $("#venuePickerAutoBtn").addEventListener("click", () => {
    state.instantSelectedWoltSlugs.clear();
    updateVenuePickerToggleText();
    renderInstantVenuePicker();
    showToast(t("toastResetAutoPick"));
  });

  $("#venuePickerRefreshBtn").addEventListener("click", () => loadInstantVenues(true));

  function updateInstantStatusStrip() {
    const data = state.instantVenuesData;
    const statInst = $("#statInstant");
    if (!data) {
      if (statInst) statInst.textContent = t("statInstantDefault");
      return;
    }
    const woltList = data.wolt_venues || [];
    const openWolt = woltList.filter((v) => v.is_open).length;
    const cityDisplay = getSelectedCityDisplay() || data.city;
    $("#instantWoltStatus").textContent = t("instantWoltOpenStatus", {
      open: openWolt,
      total: woltList.length,
      city: cityDisplay,
    });
    if (data.yango_deli) {
      const y = data.yango_deli;
      $("#instantYangoStatus").textContent = t("instantYangoStatus", {
        state: y.is_open ? t("statusOpen") : t("statusClosed"),
        eta: y.eta_label || t("statusFast"),
        min: fmtNis(y.min_order_nis),
      });
    } else {
      $("#instantYangoStatus").textContent = t("instantYangoUnavailableCity", { city: cityDisplay });
    }
    if (statInst) {
      statInst.textContent = t("statInstantLive", {
        wolt: openWolt,
        yango: data.yango_deli ? t("statInstantPlusYango") : "",
      });
    }
  }

  async function loadInstantVenues(force = false) {
    if (state.instantVenuesData && !force) return;
    const city = $("#instantCity").value;
    const cityDisplay = getSelectedCityDisplay();
    const qs = new URLSearchParams({ city, limit_wolt: "24" });
    if (state.instantCustomLat != null && state.instantCustomLon != null) {
      qs.set("lat", String(state.instantCustomLat));
      qs.set("lon", String(state.instantCustomLon));
    }
    $("#instantWoltStatus").textContent = t("instantWoltDiscoveringCity", { city: cityDisplay });
    $("#instantYangoStatus").textContent = t("instantYangoCheckingCity", { city: cityDisplay });
    try {
      const data = await apiFetch(`/api/instant/venues?${qs.toString()}`);
      state.instantVenuesData = data;
      updateInstantStatusStrip();
      renderInstantVenuePicker();
    } catch (err) {
      $("#instantWoltStatus").textContent = t("instantWoltUnavailable");
      $("#instantYangoStatus").textContent = t("instantYangoUnavailable");
      showToast(t("toastVenueDiscoveryErr", { err: err.message }), true);
    }
  }

  function renderInstantVenuePicker() {
    const grid = $("#instantVenuePickerGrid");
    const list = state.instantVenuesData?.wolt_venues || [];
    if (!list.length) {
      grid.innerHTML = `<div class="muted" style="padding:0.5rem;">${esc(t("venuePickerEmpty"))}</div>`;
      return;
    }
    grid.innerHTML = list.map((v) => {
      const sel = state.instantSelectedWoltSlugs.has(v.slug);
      const distKm = v.distance_m != null ? `${(v.distance_m / 1000).toFixed(1)} ${t("kmUnit")}` : "";
      return `
        <label class="venue-pick-card${sel ? " selected" : ""}" data-slug="${esc(v.slug)}">
          <input type="checkbox" ${sel ? "checked" : ""} />
          <div style="min-width:0;flex:1;">
            <div style="font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;" dir="auto">${esc(v.name)}</div>
            <div class="venue-pick-meta">
              <span><span class="dot ${v.is_open ? "dot-open" : "dot-closed"}" style="display:inline-block;margin-inline-end:4px;"></span>${esc(v.is_open ? t("statusOpen") : t("statusClosed"))}</span>
              ${v.eta_label ? `<span>⚡ ${esc(v.eta_label)}</span>` : ""}
              ${v.rating ? `<span>★ ${ltr(esc(v.rating))}</span>` : ""}
              ${distKm ? `<span>${esc(distKm)}</span>` : ""}
            </div>
          </div>
        </label>
      `;
    }).join("");

    grid.querySelectorAll(".venue-pick-card").forEach((card) => {
      const slug = card.dataset.slug;
      const cb = card.querySelector("input");
      cb.addEventListener("change", () => {
        if (cb.checked) state.instantSelectedWoltSlugs.add(slug);
        else state.instantSelectedWoltSlugs.delete(slug);
        card.classList.toggle("selected", cb.checked);
        updateVenuePickerToggleText();
      });
    });
  }

  $("#instantForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!state.shoppingList.length) {
      showToast(t("toastAddItemFirst"), true);
      $("#instantCatalogInput").focus();
      return;
    }

    const structuredItems = buildApiPayloadItems();
    const btn = $("#instantSubmitBtn");
    const container = $("#instantResults");
    btn.disabled = true;

    const city = $("#instantCity").value;
    const cityDisplay = getSelectedCityDisplay();
    const customSlugs = Array.from(state.instantSelectedWoltSlugs);
    renderLoading(
      container,
      t("loadingInstant", {
        n: structuredItems.length,
        yango: state.instantPlatforms.yango_deli ? t("loadingInstantYango") : "",
        direct: state.instantPlatforms.direct_express ? t("loadingInstantDirect") : "",
        city: cityDisplay,
      })
    );

    try {
      const payload = {
        items: structuredItems,
        city,
        lat: state.instantCustomLat,
        lon: state.instantCustomLon,
        wolt_plus: $("#instantWoltPlus").checked,
        include_wolt_market: state.instantPlatforms.wolt_market,
        include_wolt_chains: state.instantPlatforms.wolt_chains,
        include_yango_deli: state.instantPlatforms.yango_deli,
        include_direct_express: state.instantPlatforms.direct_express,
        include_good_pharm: state.instantPlatforms.good_pharm,
        include_scheduled_benchmark: state.instantPlatforms.scheduled_benchmark,
        selected_wolt_slugs: customSlugs.length ? customSlugs : null,
        max_wolt_venues: Number($("#instantMaxWolt").value) || 7,
        sort_by: state.instantSort,
        apply_discounts: $("#instantApplyDiscounts").checked,
        allow_private_label: state.allowCheaperBrands,
      };
      const data = await apiFetch("/api/instant/compare", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      state.lastInstantResult = data;
      state.instantSkippedItems = new Set();
      state.instantAcceptedSwaps = new Map();
      state.instantOpenSearchKey = null;
      state.instantLiveSearchCache = new Map();
      state.instantActiveVenueId = data.best_value_venue_id || (data.venue_summaries?.[0]?.venue_id ?? null);
      renderInstantComparison(data);
    } catch (err) {
      renderError(container, err);
    } finally {
      btn.disabled = false;
    }
  });

  function computeInstantView(data) {
    const allItems = data.items || [];
    const activeEntries = allItems
      .map((it, idx) => ({ it, idx }))
      .filter(({ idx }) => !state.instantSkippedItems.has(idx));
    const skippedEntries = allItems
      .map((it, idx) => ({ it, idx }))
      .filter(({ idx }) => state.instantSkippedItems.has(idx));
    const totalActive = activeEntries.length;
    const rawSummaries = data.venue_summaries || [];

    const itemMeta = new Map();
    const openSummaries = rawSummaries.filter((s) => s.is_open);
    for (const { it, idx } of activeEntries) {
      const availVenues = [];
      const prices = [];
      for (const s of rawSummaries) {
        const m = (it.matches || {})[s.venue_id];
        if (m) {
          if (s.is_open) availVenues.push(s.name.split("|")[0].trim());
          prices.push((m.price_nis || 0) * (it.quantity || 1));
        }
      }
      const medCost = it.median_cost_nis > 0 ? it.median_cost_nis : medianNum(prices);
      const isBottleneck = openSummaries.length >= 2 && availVenues.length < Math.ceil(openSummaries.length * 0.5);
      itemMeta.set(idx, { availVenues, medCost, isBottleneck });
    }

    const derived = rawSummaries.map((s) => {
      let matchedCount = 0;
      let acceptedSwapCount = 0;
      let availableSwapCount = 0;
      const foundList = [];
      const missingList = [];
      const swapList = [];
      let itemsSubtotal = 0;
      let imputedFull = 0;

      for (const { it, idx } of activeEntries) {
        const exact = (it.matches || {})[s.venue_id] || null;
        const subOpts = getSubOptions(it, s.venue_id);
        const sub = subOpts[0] || null;
        const swapKey = `${s.venue_id}::${idx}`;
        const chosenSwap = !exact ? (state.instantAcceptedSwaps.get(swapKey) || null) : null;
        const eff = exact || chosenSwap;
        if (eff) {
          matchedCount++;
          if (chosenSwap) acceptedSwapCount++;
          foundList.push({ item: it, idx, match: eff, isSwap: Boolean(chosenSwap) });
          const line = (eff.price_nis || 0) * (it.quantity || 1);
          itemsSubtotal += line;
          imputedFull += line;
        } else {
          missingList.push({ item: it, idx, sub, subOpts });
          if (sub) {
            availableSwapCount++;
            swapList.push({ item: it, idx, sub, subOpts });
          }
          imputedFull += itemMeta.get(idx)?.medCost || 0;
        }
      }

      const subtotalR = round2(itemsSubtotal);
      const missingCount = missingList.length;
      const isComplete = totalActive > 0 && missingCount === 0;

      const rawDeliv = s.raw_delivery_fee_nis || 0;
      let effDeliv = 0;
      let wplusSaved = 0;
      let serviceFee = 0;
      let smallOrderFee = 0;
      let meetsMin = null;
      let canCheckout = matchedCount > 0;
      let minOrderGap = 0;

      if (matchedCount > 0) {
        if (s.platform === "wolt") {
          const minOrd = s.min_order_nis || 70;
          serviceFee = round2(Math.min(5.90, Math.max(1.00, subtotalR * 0.05)));
          smallOrderFee = subtotalR < minOrd ? round2(minOrd - subtotalR) : 0;
          if (data.wolt_plus && s.wolt_plus_eligible && subtotalR >= minOrd) {
            wplusSaved = rawDeliv;
            effDeliv = 0;
          } else {
            effDeliv = rawDeliv;
          }
          meetsMin = subtotalR >= minOrd;
          canCheckout = true;
          minOrderGap = round2(Math.max(0, minOrd - subtotalR));
        } else {
          effDeliv = (s.free_delivery_threshold_nis != null && subtotalR >= s.free_delivery_threshold_nis) ? 0 : rawDeliv;
          if (s.min_order_nis != null) {
            meetsMin = subtotalR >= s.min_order_nis;
            canCheckout = Boolean(meetsMin);
            minOrderGap = round2(Math.max(0, s.min_order_nis - subtotalR));
          }
        }
      }

      let clubDisc = s.club_discount_nis || 0;
      if (s.club_discount_pct && matchedCount > 0) {
        clubDisc = round2((subtotalR + effDeliv + serviceFee) * (s.club_discount_pct / 100));
      } else if (matchedCount === 0) {
        clubDisc = 0;
      }

      const grandBeforeClub = matchedCount > 0 ? round2(Math.max(0, subtotalR + effDeliv + serviceFee + smallOrderFee)) : 0;
      const grandTotal = matchedCount > 0 ? round2(Math.max(0, grandBeforeClub - clubDisc)) : 0;
      const untouched = state.instantSkippedItems.size === 0 && acceptedSwapCount === 0;
      const effComp = untouched && s.effective_comparable_total_nis != null
        ? s.effective_comparable_total_nis
        : (matchedCount > 0 ? round2(Math.max(0, imputedFull + effDeliv + serviceFee + smallOrderFee - clubDisc)) : null);

      let tier;
      if (matchedCount === 0) tier = 5;
      else if (!s.is_open) tier = 4;
      else if (isComplete) {
        if (canCheckout) tier = 0;
        else if (minOrderGap <= Math.max(60, subtotalR * 0.5)) tier = 1;
        else tier = 3;
      } else {
        tier = canCheckout ? 2 : 3;
      }

      return {
        ...s,
        matched_count: matchedCount,
        missing_count: missingCount,
        substitute_count: availableSwapCount,
        accepted_swap_count: acceptedSwapCount,
        is_complete: isComplete,
        missing_items: missingList.map((e) => e.item.query),
        items_subtotal_nis: subtotalR,
        effective_delivery_fee_nis: effDeliv,
        wolt_plus_saved_nis: wplusSaved,
        service_fee_nis: serviceFee,
        small_order_fee_nis: smallOrderFee,
        meets_min_order: meetsMin,
        can_checkout: canCheckout,
        min_order_gap_nis: minOrderGap,
        club_discount_nis: clubDisc,
        grand_total_nis: grandTotal,
        effective_comparable_total_nis: effComp,
        _tier: tier,
        _foundList: foundList,
        _missingList: missingList,
        _swapList: swapList,
      };
    });

    const sortFn = (a, b) => {
      if (state.instantSort === "fastest") {
        return (a._tier - b._tier)
          || (a.missing_count - b.missing_count)
          || ((a.eta_min ?? 999) - (b.eta_min ?? 999))
          || ((a.eta_max ?? 999) - (b.eta_max ?? 999))
          || ((a.effective_comparable_total_nis ?? 1e9) - (b.effective_comparable_total_nis ?? 1e9));
      }
      if (state.instantSort === "coverage") {
        return ((a.matched_count > 0 ? 0 : 1) - (b.matched_count > 0 ? 0 : 1))
          || (a.missing_count - b.missing_count)
          || ((a.is_open ? 0 : 1) - (b.is_open ? 0 : 1))
          || ((a.can_checkout ? 0 : 1) - (b.can_checkout ? 0 : 1))
          || ((a.effective_comparable_total_nis ?? 1e9) - (b.effective_comparable_total_nis ?? 1e9));
      }
      if (state.instantSort === "subtotal") {
        return (a._tier - b._tier)
          || (a.missing_count - b.missing_count)
          || ((a.items_subtotal_nis || 1e9) - (b.items_subtotal_nis || 1e9));
      }
      return (a._tier - b._tier)
        || (a.missing_count - b.missing_count)
        || ((a.effective_comparable_total_nis ?? 1e9) - (b.effective_comparable_total_nis ?? 1e9));
    };

    const summaries = derived.slice().sort(sortFn);
    const byId = Object.fromEntries(summaries.map((s) => [s.venue_id, s]));
    const matchedVenues = summaries.filter((s) => s.matched_count > 0);
    const completeVenues = matchedVenues.filter((s) => s.is_complete);
    const partialVenues = matchedVenues.filter((s) => !s.is_complete);
    const zeroVenues = summaries.filter((s) => s.matched_count === 0);

    let bestVal = null;
    let fastest = null;
    if (matchedVenues.length) {
      const bestTier = Math.min(...matchedVenues.map((s) => s._tier));
      const poolTier = matchedVenues.filter((s) => s._tier === bestTier);
      const minMiss = Math.min(...poolTier.map((s) => s.missing_count));
      const awardPool = poolTier.filter((s) => s.missing_count === minMiss);
      bestVal = awardPool.slice().sort((a, b) => (a.effective_comparable_total_nis ?? 1e9) - (b.effective_comparable_total_nis ?? 1e9))[0];
      fastest = awardPool.slice().sort((a, b) => (
        ((a.eta_min ?? 999) - (b.eta_min ?? 999))
        || ((a.eta_max ?? 999) - (b.eta_max ?? 999))
        || ((a.effective_comparable_total_nis ?? 1e9) - (b.effective_comparable_total_nis ?? 1e9))
      ))[0];
    }

    let savingsTip = null;
    if (bestVal && bestVal.is_complete && bestVal.effective_comparable_total_nis != null) {
      const cand = partialVenues.find((s) => {
        if (!s.is_open || !s.can_checkout || s.missing_count > 2 || s.effective_comparable_total_nis == null) return false;
        const diff = round2(bestVal.effective_comparable_total_nis - s.effective_comparable_total_nis);
        return diff >= 15 || (s.substitute_count >= s.missing_count && diff >= 8);
      });
      if (cand) {
        savingsTip = {
          venue: cand,
          diff: round2(bestVal.effective_comparable_total_nis - cand.effective_comparable_total_nis),
          missingNames: cand.missing_items,
          canCompleteWithSwaps: cand.substitute_count >= cand.missing_count,
        };
      }
    }

    return {
      totalActive,
      activeEntries,
      skippedEntries,
      itemMeta,
      summaries,
      byId,
      matchedVenues,
      completeVenues,
      partialVenues,
      zeroVenues,
      bestVal,
      fastest,
      savingsTip,
    };
  }

  function formatCompactFees(s) {
    const parts = [];
    if (s.wolt_plus_saved_nis > 0) parts.push(t("feeWoltPlus"));
    else if (s.effective_delivery_fee_nis === 0) parts.push(t("feeFreeDeliv"));
    else parts.push(t("feeDeliv", { amount: fmtNis(s.effective_delivery_fee_nis) }));
    if (s.service_fee_nis > 0) parts.push(t("feeSvc", { amount: fmtNis(s.service_fee_nis) }));
    if (s.small_order_fee_nis > 0) parts.push(t("feeMin", { amount: fmtNis(s.small_order_fee_nis) }));
    if (s.club_discount_nis > 0) parts.push(t("feeClub", { amount: fmtNis(s.club_discount_nis) }));
    return parts.join(" · ");
  }

  function renderInstantComparison(data) {
    const container = $("#instantResults");
    const rawSummaries = data.venue_summaries || [];
    if (!rawSummaries.length) {
      container.innerHTML = `<div class="empty-state"><div class="empty-icon">🤷</div><h2>${esc(t("noInstantVenuesTitle"))}</h2><p>${esc((data.notes || []).join(" · "))}</p></div>`;
      return;
    }

    const view = computeInstantView(data);
    const {
      totalActive,
      activeEntries,
      skippedEntries,
      itemMeta,
      summaries,
      byId,
      matchedVenues,
      completeVenues,
      partialVenues,
      zeroVenues,
      bestVal,
      fastest,
      savingsTip,
    } = view;

    if (!state.instantActiveVenueId || !byId[state.instantActiveVenueId]) {
      state.instantActiveVenueId = bestVal?.venue_id || summaries[0].venue_id;
    }
    const activeVenue = byId[state.instantActiveVenueId] || bestVal;

    let html = "";

    if (data.dietary_warnings?.length) {
      html += `<div class="banner"><strong>${esc(t("dietaryAlert"))}</strong> ${data.dietary_warnings.map(esc).join(" · ")}</div>`;
    }

    if (skippedEntries.length) {
      html += `
        <div class="skipped-items-bar" dir="auto">
          <div class="skipped-chips-wrap">
            <strong>${esc(t("skippedLabel", { n: skippedEntries.length }))}</strong>
            ${skippedEntries.map(({ it, idx }) => `
              <button type="button" class="skipped-chip" data-instant-restore="${idx}" title="${esc(t("restoreItemTitle"))}">
                <span>${esc(it.query)}</span><span>↩</span>
              </button>
            `).join("")}
          </div>
          <button type="button" class="btn btn-ghost btn-sm" id="instantRestoreAllBtn">${esc(t("btnRestoreAll"))}</button>
        </div>
      `;
    }

    // 1. Honest Top Winner Bar
    if (bestVal && totalActive > 0) {
      const isPartialHero = !bestVal.is_complete || !bestVal.can_checkout;
      const accent = isPartialHero
        ? "hero-amber"
        : (bestVal.platform === "wolt" ? "wolt-accent" : (bestVal.platform === "yango_deli" ? "yango-accent" : ""));
      const heroTag = bestVal.is_complete
        ? (bestVal.can_checkout
          ? t("instantHeroComplete")
          : t("instantHeroCompleteMin", { gap: fmtNis(bestVal.min_order_gap_nis) }))
        : t("instantHeroPartial", { matched: bestVal.matched_count, total: totalActive, missing: bestVal.missing_count });

      html += `
        <div class="instant-hero-bar ${accent}">
          <div class="instant-hero-left">
            <div class="badges-row">
              <span class="winner-tag">${esc(heroTag)}</span>
              ${platformBadgeHtml(bestVal.platform, bestVal.platform_label)}
              ${bestVal.eta_label ? `<span class="badge badge-eta">⚡ ${esc(bestVal.eta_label)}</span>` : ""}
              <span class="badge ${bestVal.is_complete ? "badge-double" : "badge-warn"}">
                ${esc(t("badgeFoundCount", { matched: bestVal.matched_count, total: totalActive, swapped: bestVal.accepted_swap_count ? t("swappedShort", { n: bestVal.accepted_swap_count }) : "" }))}
              </span>
              ${!bestVal.can_checkout && bestVal.min_order_nis ? `<span class="badge badge-err">${esc(t("badgeMinGapShort", { min: fmtNis(bestVal.min_order_nis), gap: fmtNis(bestVal.min_order_gap_nis) }))}</span>` : ""}
            </div>
            <h3 dir="auto">${esc(bestVal.name)}</h3>
            ${!bestVal.is_complete ? `
              <div class="hero-missing-inline" dir="auto">
                <span>${esc(t("missingLabel"))}</span>
                ${bestVal._missingList.map(({ item, idx, sub }) => `
                  <span class="missing-chip">✕ ${esc(item.query)}</span>
                  ${sub ? `<button type="button" class="inline-swap-btn" data-instant-swap="${esc(bestVal.venue_id)}" data-item-idx="${idx}">${esc(t("btnSwapInline", { name: sub.name.slice(0, 24), price: fmtNis(sub.price_nis) }))}</button>` : ""}
                  <button type="button" class="inline-action-btn" data-instant-skip="${idx}">${esc(t("btnSkip"))}</button>
                `).join("")}
              </div>
            ` : ""}
          </div>
          <div class="instant-hero-right">
            <div style="text-align:end;">
              <div class="big-price" style="font-size:1.45rem;">${nisIso(bestVal.grand_total_nis)}</div>
              <div class="price-sub">
                ${bestVal.is_complete
                  ? esc(formatCompactFees(bestVal))
                  : esc(t("partialItemsOnly", { matched: bestVal.matched_count, total: totalActive, est: fmtNis(bestVal.effective_comparable_total_nis) }))}
              </div>
            </div>
            <div class="basket-quick-btns">
              <button type="button" class="btn btn-primary btn-sm open-instant-handoff-btn" data-venue-id="${esc(bestVal.venue_id)}">
                ${esc(bestVal.direct_chain_id ? t("btnFillCart") : t("btnOrderChecklist"))}
              </button>
              <a class="btn btn-ghost btn-sm" href="${esc(bestVal.url)}" target="_blank" rel="noopener">${esc(t("btnOpenShort"))}</a>
            </div>
          </div>
        </div>
      `;
    }

    if (savingsTip) {
      const sv = savingsTip.venue;
      const namesHtml = `<em>${esc(savingsTip.missingNames.join(", "))}</em>`;
      html += `
        <div class="savings-tip-banner" dir="auto">
          <div>
            💡 <strong>${esc(t("worthKnowing"))}</strong> <strong>${esc(sv.name.split("|")[0].trim())}</strong>
            <strong>${esc(t("cheaperBy", { diff: fmtNis(savingsTip.diff) }))}</strong>
            ${savingsTip.canCompleteWithSwaps
              ? t("ifAcceptSwaps", { n: sv.substitute_count, names: namesHtml })
              : t("ifSkipItems", { names: namesHtml })}
          </div>
          <div class="basket-quick-btns">
            ${savingsTip.canCompleteWithSwaps ? `
              <button type="button" class="inline-swap-btn" data-instant-swap-all="${esc(sv.venue_id)}">${esc(t("btnAcceptSwaps", { n: sv.substitute_count }))}</button>
            ` : ""}
            <button type="button" class="inline-action-btn" data-inspect-venue="${esc(sv.venue_id)}">${esc(t("btnInspectStore"))}</button>
          </div>
        </div>
      `;
    }

    const quickNotes = [];
    if (fastest && bestVal && fastest.venue_id !== bestVal.venue_id) {
      quickNotes.push(t("noteFastest", {
        complete: fastest.is_complete ? t("noteCompleteWord") : "",
        name: esc(fastest.name),
        eta: esc(fastest.eta_label || t("statusFast")),
        price: nisIso(fastest.grand_total_nis),
      }));
    }
    if (data.wolt_vs_yango && state.instantSkippedItems.size === 0 && state.instantAcceptedSwaps.size === 0) {
      const h = data.wolt_vs_yango;
      if (h.same_coverage !== false) {
        if (h.winner === "yango_deli") {
          quickNotes.push(t("noteYangoBeatsWolt", { diff: nisIso(h.diff_nis) }));
        } else if (h.winner === "wolt") {
          quickNotes.push(t("noteWoltBeatsYango", { name: esc(h.wolt_venue_name), diff: nisIso(h.diff_nis) }));
        }
      } else if (h.winner === "wolt") {
        quickNotes.push(t("noteWoltBetterCov", { name: esc(h.wolt_venue_name), wolt: h.wolt_matched, yango: h.yango_matched, total: totalActive }));
      } else if (h.winner === "yango_deli") {
        quickNotes.push(t("noteYangoBetterCov", { wolt: h.wolt_matched, yango: h.yango_matched, total: totalActive }));
      }
    }
    if (data.scheduled_benchmark && state.instantSkippedItems.size === 0) {
      const b = data.scheduled_benchmark;
      const diffTxt = b.instant_premium_nis <= 0
        ? t("noteBenchSaves", { amount: fmtNis(Math.abs(b.instant_premium_nis)) })
        : t("noteBenchPremium", { amount: fmtNis(b.instant_premium_nis) });
      quickNotes.push(t("noteBenchmark", {
        name: esc(b.display_name),
        price: nisIso(b.net_effective_total_nis),
        diff: esc(diffTxt),
      }));
    }
    if (quickNotes.length) {
      html += `<div class="instant-quick-notes">${quickNotes.map((n) => `<span>${n}</span>`).join("")}</div>`;
    }

    // 2. Found, Swaps & Missing Items Inspector
    if (activeVenue) {
      const foundList = activeVenue._foundList;
      const missingList = activeVenue._missingList;
      const swapList = activeVenue._swapList;

      const renderPill = (s) => `
        <button type="button" class="store-pill${s.venue_id === activeVenue.venue_id ? " active" : ""}${!s.is_complete ? " partial-pill" : ""}" data-inspect-venue="${esc(s.venue_id)}" dir="auto">
          <span>${esc(s.name.split("|")[0].trim())}</span>
          <span class="store-pill-price">${s.matched_count > 0 ? nisIso(s.grand_total_nis) : "—"}</span>
          <span class="${s.is_complete ? "muted" : "store-pill-miss"}" style="font-size:0.74rem;">${s.is_complete ? `✓ ${ltr(`${s.matched_count}/${totalActive}`)}` : ltr(`${s.matched_count}/${totalActive}`)}</span>
          ${s.substitute_count > 0 ? `<span class="store-pill-swap" title="${esc(t("similarTooltip"))}">⇄${s.substitute_count}</span>` : ""}
        </button>
      `;

      html += `
        <div class="items-inspector">
          <div class="store-pills-bar" role="tablist" aria-label="${esc(t("inspectStoreAria"))}">
            ${completeVenues.map(renderPill).join("")}
            ${completeVenues.length && (partialVenues.length || zeroVenues.length) ? `<span class="store-pill-sep" aria-hidden="true"></span>` : ""}
            ${partialVenues.map(renderPill).join("")}
            ${zeroVenues.map(renderPill).join("")}
          </div>

          <div class="inspector-head">
            <div style="display:flex;align-items:center;gap:0.5rem;flex-wrap:wrap;">
              <strong dir="auto">${esc(activeVenue.name)}</strong>
              ${platformBadgeHtml(activeVenue.platform, activeVenue.platform_label)}
              ${activeVenue.eta_label ? `<span class="badge badge-eta">⚡ ${esc(activeVenue.eta_label)}</span>` : ""}
              ${activeVenue.cibus_accepted ? `<span class="badge badge-yango">${esc(t("cibusBadge"))}</span>` : ""}
              ${!activeVenue.can_checkout && activeVenue.min_order_nis
                ? `<span class="badge badge-err">${esc(t("badgeBelowMinGap", { min: fmtNis(activeVenue.min_order_nis), gap: fmtNis(activeVenue.min_order_gap_nis) }))}</span>`
                : (activeVenue.meets_min_order === false && activeVenue.min_order_nis
                  ? `<span class="badge badge-warn">${esc(t("badgeSmallOrderFee", { fee: fmtNis(activeVenue.small_order_fee_nis) }))}</span>`
                  : "")}
            </div>
            <div class="badges-row">
              <span class="badge badge-double">${esc(t("badgeFoundPanel", { n: foundList.length, replaced: activeVenue.accepted_swap_count ? t("badgeReplacedSuffix", { n: activeVenue.accepted_swap_count }) : "" }))}</span>
              ${swapList.length ? `<span class="badge badge-blue">${esc(t("badgeSimilarAvail", { n: swapList.length }))}</span>` : ""}
              ${missingList.length ? `<span class="badge badge-err">${esc(t("badgeOutOfStock", { n: missingList.length }))}</span>` : `<span class="badge badge-double">${esc(t("badgeAllMatched", { n: totalActive }))}</span>`}
            </div>
          </div>

          ${missingList.length ? `
            <div class="missing-items-panel" dir="auto">
              <div style="display:flex;justify-content:space-between;align-items:center;gap:0.5rem;flex-wrap:wrap;">
                <strong style="color:var(--amber-text);">${esc(t("missingPanelHead", { n: missingList.length }))}</strong>
                ${swapList.length > 1 ? `<button type="button" class="inline-swap-btn" data-instant-swap-all="${esc(activeVenue.venue_id)}">${esc(t("btnAutoReplaceAll", { n: swapList.length }))}</button>` : ""}
              </div>
              ${missingList.map(({ item, idx, subOpts }) => {
                const meta = itemMeta.get(idx) || { availVenues: [], isBottleneck: false };
                const availTxt = meta.availVenues.length
                  ? `${t("exactInStockAt", { stores: meta.availVenues.slice(0, 4).join(", ") })}${meta.availVenues.length > 4 ? ` +${meta.availVenues.length - 4}` : ""}`
                  : t("exactOutEverywhere");
                const searchKey = `${activeVenue.venue_id}::${idx}`;
                const searchOpen = state.instantOpenSearchKey === searchKey;
                const liveCache = state.instantLiveSearchCache.get(searchKey);
                const seedQ = liveCache?.query || extractQuickSearchSeed(item.query);
                const storeShort = activeVenue.name.split("|")[0].trim();
                return `
                  <div class="missing-card">
                    <div class="missing-card-head">
                      <div class="missing-item-info">
                        <div>
                          <span class="missing-chip">✕ ${esc(item.query)}${item.quantity !== 1 ? ` ${ltr(`x${item.quantity}`)}` : ""}</span>
                          ${meta.isBottleneck ? `<span class="badge badge-warn" style="margin-inline-start:0.3rem;">${esc(t("badgeBottleneck"))}</span>` : ""}
                        </div>
                        <div class="missing-item-avail">${esc(availTxt)}</div>
                      </div>
                      <div class="missing-item-actions">
                        <button type="button" class="inline-action-btn" data-open-store-search="${esc(searchKey)}" title="${esc(t("searchStoreTooltip"))}">
                          ${esc(searchOpen ? t("btnCloseSearch") : t("btnSearchStore"))}
                        </button>
                        <button type="button" class="inline-action-btn" data-instant-skip="${idx}" title="${esc(t("skipInstantTooltip"))}">${esc(t("btnSkipX"))}</button>
                      </div>
                    </div>

                    ${subOpts && subOpts.length ? `
                      <div class="similar-options-list">
                        <div class="similar-label">${esc(t("similarAtStore", { store: storeShort }))}</div>
                        ${subOpts.map((sub, optIdx) => `
                          <div class="similar-opt-row">
                            <div class="found-row-main">
                              ${sub.image_url ? `<img class="found-thumb" src="${esc(sub.image_url)}" alt="" loading="lazy" onerror="this.style.display='none'" />` : ""}
                              <div class="found-row-text">
                                <div style="font-weight:500;">${esc(sub.name)}</div>
                                <div class="found-row-sub">
                                  <strong style="color:var(--green);">${nisIso(sub.price_nis * item.quantity)}</strong>
                                  ${sub.unit_info ? ` · ${esc(sub.unit_info)}` : ""}
                                  ${sub.price_per_unit ? ` · ${esc(sub.price_per_unit)}` : ""}
                                </div>
                              </div>
                            </div>
                            <button type="button" class="inline-swap-btn" data-instant-swap="${esc(activeVenue.venue_id)}" data-item-idx="${idx}" data-sub-idx="${optIdx}">${esc(t("btnReplace"))}</button>
                          </div>
                        `).join("")}
                      </div>
                    ` : ""}

                    ${searchOpen ? `
                      <div class="store-replace-search" data-search-box="${esc(searchKey)}">
                        <div class="store-replace-search-row">
                          <input type="text" class="store-replace-input" data-search-input="${esc(searchKey)}" dir="auto" value="${esc(seedQ)}" placeholder="${esc(t("searchStorePlaceholder", { store: storeShort }))}" />
                          <button type="button" class="btn btn-primary btn-sm" data-run-store-search="${esc(searchKey)}">${esc(t("btnSearch"))}</button>
                        </div>
                        <div class="store-replace-results">
                          ${liveCache?.loading
                            ? `<div class="muted" style="font-size:0.78rem;padding:0.25rem 0;">${esc(t("searchingStore", { store: storeShort }))}</div>`
                            : liveCache?.error
                              ? `<div class="item-missing">${esc(liveCache.error)}</div>`
                              : liveCache?.items?.length
                                ? liveCache.items.map((cand, cIdx) => `
                                    <div class="similar-opt-row" style="margin-top:0.25rem;">
                                      <div class="found-row-main">
                                        ${cand.image_url ? `<img class="found-thumb" src="${esc(cand.image_url)}" alt="" loading="lazy" onerror="this.style.display='none'" />` : ""}
                                        <div class="found-row-text">
                                          <div style="font-weight:500;">${esc(cand.name)}</div>
                                          <div class="found-row-sub">
                                            <strong style="color:var(--green);">${nisIso(cand.price_nis * item.quantity)}</strong>
                                            ${cand.unit_info ? ` · ${esc(cand.unit_info)}` : ""}
                                          </div>
                                        </div>
                                      </div>
                                      <button type="button" class="inline-swap-btn" data-pick-live-swap="${esc(searchKey)}" data-live-idx="${cIdx}">${esc(t("btnReplace"))}</button>
                                    </div>
                                  `).join("")
                                : (liveCache ? `<div class="muted" style="font-size:0.78rem;">${esc(t("noStoreSearchMatches"))}</div>` : "")}
                        </div>
                      </div>
                    ` : ""}
                  </div>
                `;
              }).join("")}
            </div>
          ` : ""}

          <div class="found-list">
            ${foundList.length ? foundList.map(({ item, idx, match, isSwap }) => {
              const lineTotal = match.price_nis * item.quantity;
              const isCheapest = !isSwap && item.cheapest_venue_id === activeVenue.venue_id;
              const showQuerySub = shouldShowForQuery(item.query, match.name, isSwap);
              const subParts = [];
              if (showQuerySub) subParts.push(`${esc(isSwap ? t("replacedFor") : t("forQuery"))} ${esc(item.query)}`);
              if (match.unit_info) subParts.push(esc(match.unit_info));
              if (isCheapest) subParts.push(`<span style="color:var(--green);font-weight:600;">${esc(t("lowestPriceTag"))}</span>`);
              return `
                <div class="found-row${isSwap ? " swap-accepted-row" : ""}">
                  <div class="found-row-main" dir="auto">
                    <span class="found-check" aria-hidden="true">${isSwap ? "⇄" : "✓"}</span>
                    ${match.image_url ? `<img class="found-thumb" src="${esc(match.image_url)}" alt="" loading="lazy" onerror="this.style.display='none'" />` : ""}
                    <div class="found-row-text">
                      <div>
                        ${isSwap ? `<span class="badge badge-blue" style="margin-inline-end:0.35rem;">${esc(t("badgeReplaced"))}</span>` : ""}
                        ${match.product_url
                          ? `<a class="found-row-title" href="${esc(match.product_url)}" target="_blank" rel="noopener">${esc(match.name)} ↗</a>`
                          : `<span class="found-row-title">${esc(match.name)}</span>`}
                        ${match.discount_label ? `<span class="badge badge-yango" style="margin-inline-start:0.35rem;">${esc(match.discount_label)}</span>` : ""}
                      </div>
                      ${subParts.length ? `<div class="found-row-sub">${subParts.join(" · ")}</div>` : ""}
                    </div>
                  </div>
                  <div class="found-row-right">
                    ${isSwap ? `<button type="button" class="inline-action-btn" data-instant-swap="${esc(activeVenue.venue_id)}" data-item-idx="${idx}">${esc(t("btnUndo"))}</button>` : ""}
                    ${item.quantity !== 1 ? `<span class="badge">${ltr(`x${item.quantity}`)}</span>` : ""}
                    <strong style="color:var(--green);">${nisIso(lineTotal)}</strong>
                    ${match.original_price_nis ? `<span class="strike-price">${nisIso(match.original_price_nis * item.quantity)}</span>` : ""}
                  </div>
                </div>
              `;
            }).join("") : `<div class="muted" style="padding:1rem;text-align:center;">${esc(t("noItemsMatchedStore"))}</div>`}
          </div>

          <div class="inspector-foot">
            <div class="muted">
              ${esc(t("footItems"))} <strong style="color:var(--text);">${nisIso(activeVenue.items_subtotal_nis)}</strong>
              · ${esc(formatCompactFees(activeVenue))}
              · ${esc(t("footCheckout"))} <strong style="color:${activeVenue.is_complete ? "var(--green)" : "var(--text)"};">${nisIso(activeVenue.grand_total_nis)}</strong>
              ${!activeVenue.is_complete && activeVenue.effective_comparable_total_nis != null ? ` <span class="muted">(${esc(t("partialItemsOnly", { matched: activeVenue.matched_count, total: totalActive, est: fmtNis(activeVenue.effective_comparable_total_nis) }))})</span>` : ""}
            </div>
            <div class="basket-quick-btns">
              <button type="button" class="btn btn-primary btn-sm open-instant-handoff-btn" data-venue-id="${esc(activeVenue.venue_id)}">
                ${esc(activeVenue.direct_chain_id ? t("btnFillCart") : t("btnOrderChecklist"))}
              </button>
              <a class="btn btn-ghost btn-sm" href="${esc(activeVenue.url)}" target="_blank" rel="noopener">${esc(t("btnOpenStoreExt"))}</a>
            </div>
          </div>
        </div>
      `;
    }

    // 3. Grouped 5-Column Store Ranking Table
    const renderStoreRow = (s, isPartial) => {
      const isSelected = activeVenue && s.venue_id === activeVenue.venue_id;
      const missTxt = s.missing_items?.length
        ? `<div class="item-missing" dir="auto">${esc(t("missingLabel"))} ${esc(s.missing_items.slice(0, 2).join(", "))}${s.missing_items.length > 2 ? ` ${ltr(`+${s.missing_items.length - 2}`)}` : ""}</div>`
        : `<div style="color:var(--green);font-size:0.74rem;">${esc(t("allFoundCheck", { n: totalActive, swapped: s.accepted_swap_count ? t("swappedShort", { n: s.accepted_swap_count }) : "" }))}</div>`;
      return `
        <tr class="clickable-row${isSelected ? " selected-store-row" : ""}${isPartial ? " partial-store-row" : ""}" data-inspect-venue="${esc(s.venue_id)}">
          <td>
            <div dir="auto">
              <span class="dot ${s.is_open ? "dot-open" : "dot-closed"}" style="display:inline-block;margin-inline-end:5px;"></span>
              <strong>${esc(s.name)}</strong>
            </div>
            <div class="badges-row" style="margin-top:0.2rem;">
              ${platformBadgeHtml(s.platform, s.platform_label)}
              ${s.cibus_accepted ? `<span class="badge badge-yango">${esc(t("cibusBadge"))}</span>` : ""}
              ${s.substitute_count > 0 ? `<span class="badge badge-blue">${esc(t("btnSwapsAvail", { n: s.substitute_count }))}</span>` : ""}
              ${!s.can_checkout && s.min_order_nis
                ? `<span class="badge badge-err">${esc(t("badgeMinGapShort", { min: fmtNis(s.min_order_nis), gap: fmtNis(s.min_order_gap_nis) }))}</span>`
                : (s.meets_min_order === false && s.min_order_nis
                  ? `<span class="badge badge-warn">${esc(t("badgeMinShort", { min: fmtNis(s.min_order_nis) }))}</span>`
                  : "")}
            </div>
          </td>
          <td style="white-space:nowrap;">
            <strong style="color:var(--amber-text);">⚡ ${esc(s.eta_label || "—")}</strong>
          </td>
          <td>
            <strong>${ltr(`${s.matched_count}/${totalActive}`)}</strong>
            ${missTxt}
          </td>
          <td class="muted" style="font-size:0.8rem;">${esc(formatCompactFees(s))}</td>
          <td style="white-space:nowrap;">
            ${s.matched_count > 0 ? (
              s.is_complete
                ? `<strong style="color:var(--green);font-size:0.95rem;">${nisIso(s.grand_total_nis)}</strong>`
                : `<strong style="color:var(--text);font-size:0.92rem;">${nisIso(s.grand_total_nis)}</strong>
                   <div class="price-partial-note">${esc(t("partialItemsOnlyShort", { matched: s.matched_count, total: totalActive }))}</div>
                   ${s.effective_comparable_total_nis != null ? `<div class="price-imputed-note">${esc(t("estFullNote", { est: fmtNis(s.effective_comparable_total_nis) }))}</div>` : ""}`
            ) : `<span class="muted">—</span>`}
          </td>
        </tr>
      `;
    };

    html += `
      <div class="section-head" style="margin-top:0.5rem;">
        <h3>${esc(t("allStoresTitle", { n: summaries.length }))} <span class="muted" style="font-size:0.78rem;font-weight:400;">${esc(t("allStoresHint"))}</span></h3>
      </div>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>${esc(t("thStore"))}</th>
              <th>${esc(t("thEta"))}</th>
              <th>${esc(t("thCoverage"))}</th>
              <th>${esc(t("thFees"))}</th>
              <th>${esc(t("thTotal"))}</th>
            </tr>
          </thead>
          <tbody>
            ${completeVenues.length ? `
              <tr class="group-divider-row group-divider-complete">
                <td colspan="5">${esc(t("dividerCompleteStores", { items: totalActive, stores: completeVenues.length }))}</td>
              </tr>
              ${completeVenues.map((s) => renderStoreRow(s, false)).join("")}
            ` : ""}
            ${partialVenues.length ? `
              <tr class="group-divider-row group-divider-partial">
                <td colspan="5">${esc(t("dividerPartialStores", { stores: partialVenues.length }))}</td>
              </tr>
              ${partialVenues.map((s) => renderStoreRow(s, true)).join("")}
            ` : ""}
            ${zeroVenues.length ? zeroVenues.map((s) => renderStoreRow(s, true)).join("") : ""}
          </tbody>
        </table>
      </div>
    `;

    // 4. Collapsible Extra Details
    const topCols = matchedVenues.slice(0, 5);
    if (topCols.length > 1 || data.markup_comparisons?.length) {
      html += `
        <details class="details-drawer">
          <summary>${esc(t("detailsSummary", { markup: data.markup_comparisons?.length ? t("detailsMarkupSuffix") : "" }))}</summary>
          ${data.markup_comparisons?.length ? `
            <div class="markup-grid" style="margin-bottom:0.85rem;">
              ${data.markup_comparisons.map((mc) => {
                const pctStr = `${mc.items_markup_pct >= 0 ? "+" : ""}${mc.items_markup_pct}%`;
                return `
                  <div class="markup-card" dir="auto">
                    <strong>${esc(t("woltVsDirectTitle", { brand: mc.brand_label }))}</strong> ${esc(t("markupMeta", { n: mc.shared_items_count, pct: pctStr }))}
                    <div class="muted" style="font-size:0.78rem;margin-top:0.2rem;">${esc(mc.verdict)}</div>
                  </div>
                `;
              }).join("")}
            </div>
          ` : ""}
          ${topCols.length && activeEntries.length ? `
            <div class="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>${esc(t("thItem"))}</th>
                    ${topCols.map((c) => `<th dir="auto">${esc(c.name.split("|")[0].trim())} <span class="muted" style="font-weight:400;">${ltr(`(${c.matched_count}/${totalActive})`)}</span></th>`).join("")}
                  </tr>
                </thead>
                <tbody>
                  ${activeEntries.map(({ it, idx }) => `
                    <tr>
                      <td dir="auto"><strong>${esc(it.query)}</strong>${it.quantity !== 1 ? ` <span class="badge">${ltr(`x${it.quantity}`)}</span>` : ""}</td>
                      ${topCols.map((c) => {
                        const exact = (it.matches || {})[c.venue_id];
                        const subOpts = getSubOptions(it, c.venue_id);
                        const chosenSwap = !exact ? (state.instantAcceptedSwaps.get(`${c.venue_id}::${idx}`) || null) : null;
                        const isSwapped = Boolean(chosenSwap);
                        const m = exact || chosenSwap;
                        if (!m) {
                          return `<td dir="auto"><span class="item-missing">${esc(t("missingCell"))}</span>${subOpts[0] ? `<div class="muted" style="font-size:0.7rem;">⇄ ${esc(subOpts[0].name)} (${nisIso(subOpts[0].price_nis)})</div>` : ""}</td>`;
                        }
                        const isBest = !isSwapped && it.cheapest_venue_id === c.venue_id;
                        return `<td class="${isBest ? "item-cell-best" : (isSwapped ? "swap-accepted-row" : "")}" dir="auto">
                          <div class="item-cell-price">${isSwapped ? "⇄ " : ""}${nisIso(m.price_nis * it.quantity)}</div>
                          <div class="item-cell-unit">${esc(m.name)}</div>
                        </td>`;
                      }).join("")}
                    </tr>
                  `).join("")}
                </tbody>
              </table>
            </div>
          ` : ""}
        </details>
      `;
    }

    container.innerHTML = html;

    container.querySelectorAll("[data-inspect-venue]").forEach((el) => {
      el.addEventListener("click", (ev) => {
        if (ev.target.closest("a, button.open-instant-handoff-btn, button[data-instant-swap], button[data-instant-swap-all], button[data-instant-skip]")) return;
        const vid = el.dataset.inspectVenue;
        if (vid && vid !== state.instantActiveVenueId) {
          state.instantActiveVenueId = vid;
          renderInstantComparison(data);
        }
      });
    });

    container.querySelectorAll("[data-instant-skip]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.instantSkippedItems.add(Number(btn.dataset.instantSkip));
        renderInstantComparison(data);
      });
    });
    container.querySelectorAll("[data-instant-restore]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.instantSkippedItems.delete(Number(btn.dataset.instantRestore));
        renderInstantComparison(data);
      });
    });
    const restoreAll = container.querySelector("#instantRestoreAllBtn");
    if (restoreAll) {
      restoreAll.addEventListener("click", () => {
        state.instantSkippedItems.clear();
        renderInstantComparison(data);
      });
    }
    container.querySelectorAll("[data-instant-swap]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const vid = btn.dataset.instantSwap;
        const idx = Number(btn.dataset.itemIdx);
        const subIdx = Number(btn.dataset.subIdx ?? 0);
        const key = `${vid}::${idx}`;
        if (state.instantAcceptedSwaps.has(key)) {
          state.instantAcceptedSwaps.delete(key);
        } else {
          const it = (data.items || [])[idx];
          const opts = getSubOptions(it, vid);
          if (opts[subIdx]) {
            state.instantAcceptedSwaps.set(key, opts[subIdx]);
            if (state.instantOpenSearchKey === key) state.instantOpenSearchKey = null;
          }
        }
        renderInstantComparison(data);
      });
    });
    container.querySelectorAll("[data-instant-swap-all]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const vid = btn.dataset.instantSwapAll;
        (data.items || []).forEach((it, idx) => {
          const opts = getSubOptions(it, vid);
          if (!state.instantSkippedItems.has(idx) && !(it.matches || {})[vid] && opts[0]) {
            state.instantAcceptedSwaps.set(`${vid}::${idx}`, opts[0]);
          }
        });
        state.instantActiveVenueId = vid;
        renderInstantComparison(data);
      });
    });

    async function runLiveVenueReplaceSearch(searchKey, customQuery = null) {
      const [vid, idxStr] = searchKey.split("::");
      const idx = Number(idxStr);
      const it = (data.items || [])[idx];
      const q = (customQuery != null ? customQuery : extractQuickSearchSeed(it?.query || "")).trim();
      if (!q) return;
      state.instantLiveSearchCache.set(searchKey, { query: q, loading: true, items: [], error: null });
      renderInstantComparison(data);
      try {
        const qs = new URLSearchParams({ venue_id: vid, query: q, city: data.city || "תל אביב", limit: "6" });
        if (data.lat != null && data.lon != null) {
          qs.set("lat", String(data.lat));
          qs.set("lon", String(data.lon));
        }
        const res = await apiFetch(`/api/instant/venue_search?${qs.toString()}`);
        state.instantLiveSearchCache.set(searchKey, { query: q, loading: false, items: res.items || [], error: null });
      } catch (err) {
        state.instantLiveSearchCache.set(searchKey, { query: q, loading: false, items: [], error: err.message });
      }
      renderInstantComparison(data);
    }

    container.querySelectorAll("[data-open-store-search]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const sk = btn.dataset.openStoreSearch;
        if (state.instantOpenSearchKey === sk) {
          state.instantOpenSearchKey = null;
          renderInstantComparison(data);
        } else {
          state.instantOpenSearchKey = sk;
          if (!state.instantLiveSearchCache.has(sk)) {
            runLiveVenueReplaceSearch(sk);
          } else {
            renderInstantComparison(data);
          }
        }
      });
    });
    container.querySelectorAll("[data-run-store-search]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const sk = btn.dataset.runStoreSearch;
        const inp = container.querySelector(`[data-search-input="${CSS.escape(sk)}"]`);
        runLiveVenueReplaceSearch(sk, inp ? inp.value : "");
      });
    });
    container.querySelectorAll("[data-search-input]").forEach((inp) => {
      inp.addEventListener("keydown", (ev) => {
        if (ev.key === "Enter") {
          ev.preventDefault();
          runLiveVenueReplaceSearch(inp.dataset.searchInput, inp.value);
        }
      });
    });
    container.querySelectorAll("[data-pick-live-swap]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const sk = btn.dataset.pickLiveSwap;
        const cIdx = Number(btn.dataset.liveIdx);
        const cache = state.instantLiveSearchCache.get(sk);
        const picked = cache?.items?.[cIdx];
        if (picked) {
          state.instantAcceptedSwaps.set(sk, picked);
          state.instantOpenSearchKey = null;
          renderInstantComparison(data);
        }
      });
    });
  }

  // --- Instant Order Handoff / Direct Cart Fill Modal ---
  document.addEventListener("click", (e) => {
    const btn = e.target.closest(".open-instant-handoff-btn");
    if (!btn) return;
    openInstantHandoffModal(btn.dataset.venueId);
  });

  async function openInstantHandoffModal(venueId) {
    const data = state.lastInstantResult;
    if (!data) return;
    const view = computeInstantView(data);
    const summary = view.byId[venueId];
    if (!summary) return;

    if (summary.direct_chain_id) {
      const items = summary._foundList.map(({ item, match }) => ({
        sku: match.sku,
        query: item.query,
        name: match.name,
        quantity: item.quantity || 1,
        unit: item.unit || "unit",
        unit_price_nis: match.price_nis,
      }));
      if (!items.length) return;
      const modal = $("#fillModal");
      modal.classList.remove("hidden");
      $("#fillModalBadge").textContent = t("safeModeBadge");
      $("#fillModalTitle").textContent = t("fillingStoreTitle", { name: summary.name });
      $("#fillModalBody").innerHTML = `<div class="loading-state" style="border:none;background:transparent;"><div class="spinner"></div><p>${esc(t("syncingToStore", { n: items.length, chain: fmtChainName(summary.direct_chain_id) }))}</p></div>`;
      $("#fillModalFoot").innerHTML = "";
      try {
        const res = await apiFetch("/api/cart/fill", {
          method: "POST",
          body: JSON.stringify({ chain: summary.direct_chain_id, items, mode: "replace", save_to_memory: true }),
        });
        $("#fillModalTitle").textContent = `${res.display_name || summary.name} — ${res.synced_to_store ? t("cartSynced") : t("browserHandoffReady")}`;
        $("#fillModalBody").innerHTML = `
          <div class="badges-row">
            <span class="badge badge-double">${esc(t("badgeSubtotal", { amount: fmtNis(res.estimated_subtotal_nis) }))}</span>
            <span class="badge badge-eta">⚡ ${esc(summary.eta_label || "")}</span>
          </div>
          <div class="table-wrap">
            <table>
              <thead><tr><th>${esc(t("thProduct"))}</th><th>${esc(t("thQty"))}</th><th>${esc(t("thTotal"))}</th><th>${esc(t("thStatus"))}</th></tr></thead>
              <tbody>
                ${(res.lines || []).map((ln) => `
                  <tr>
                    <td dir="auto">${ln.product_url ? `<a href="${esc(ln.product_url)}" target="_blank" rel="noopener" style="color:var(--blue);">${esc(ln.name)} ↗</a>` : esc(ln.name)}</td>
                    <td>${ltr(esc(ln.quantity))}</td>
                    <td>${nisIso(ln.line_total_nis)}</td>
                    <td><span class="badge badge-double">${esc(fmtStatus(ln.status))}</span></td>
                  </tr>
                `).join("")}
              </tbody>
            </table>
          </div>
          <p class="muted" style="font-size:0.8rem;margin:0;">${esc(res.safety_notice || "")}</p>
        `;
        $("#fillModalFoot").innerHTML = `
          <button type="button" class="btn btn-ghost" id="closeInstantDirectFoot">${esc(t("btnClose"))}</button>
          ${res.cart_url ? `<a class="btn btn-primary" href="${esc(res.cart_url)}" target="_blank" rel="noopener">${esc(t("btnOpenStoreCart"))}</a>` : ""}
        `;
        $("#closeInstantDirectFoot").addEventListener("click", () => modal.classList.add("hidden"));
      } catch (err) {
        $("#fillModalTitle").textContent = t("cartFillErrorTitle");
        $("#fillModalBody").innerHTML = `<p class="muted">${esc(err.message)}</p>`;
        $("#fillModalFoot").innerHTML = `<button type="button" class="btn btn-ghost" id="closeInstantDirectErr">${esc(t("btnClose"))}</button>`;
        $("#closeInstantDirectErr").addEventListener("click", () => modal.classList.add("hidden"));
      }
      return;
    }

    const matchedRows = summary._foundList;
    const missingRows = summary._missingList.map((e) => e.item.query);
    const platLabel = fmtPlatformLabel(summary.platform, summary.platform_label);

    const modal = $("#fillModal");
    modal.classList.remove("hidden");
    $("#fillModalBadge").textContent = t("handoffDirectBadge", { platform: platLabel });
    $("#fillModalTitle").textContent = summary.name;

    $("#fillModalBody").innerHTML = `
      <div class="badges-row">
        ${platformBadgeHtml(summary.platform, summary.platform_label)}
        ${summary.eta_label ? `<span class="badge badge-eta">⚡ ${esc(summary.eta_label)}</span>` : ""}
        <span class="badge badge-double">${esc(t("badgeItems", { amount: fmtNis(summary.items_subtotal_nis) }))}</span>
        <span class="badge">${esc(t("badgeDelivery", { amount: summary.effective_delivery_fee_nis === 0 ? t("freeLabel") : fmtNis(summary.effective_delivery_fee_nis) }))}</span>
        ${summary.service_fee_nis > 0 ? `<span class="badge">${esc(t("badgeService", { amount: fmtNis(summary.service_fee_nis) }))}</span>` : ""}
        ${summary.small_order_fee_nis > 0 ? `<span class="badge badge-warn">${esc(t("badgeSmallOrder", { amount: fmtNis(summary.small_order_fee_nis) }))}</span>` : ""}
        ${summary.club_discount_nis > 0 ? `<span class="badge badge-blue">${esc(t("badgeClubDisc", { amount: fmtNis(summary.club_discount_nis), club: "" }))}</span>` : ""}
        <span class="badge badge-double"><strong>${esc(t("badgeTotalStrong", { amount: fmtNis(summary.grand_total_nis) }))}</strong></span>
      </div>
      ${missingRows.length ? `<div class="banner" dir="auto"><strong>${esc(t("missingBanner", { n: missingRows.length }))}</strong> ${missingRows.map(esc).join(", ")}</div>` : ""}
      <div class="table-wrap">
        <table>
          <thead><tr><th>${esc(t("thDone"))}</th><th>${esc(t("thProductClick"))}</th><th>${esc(t("thQty"))}</th><th>${esc(t("thLineTotal"))}</th></tr></thead>
          <tbody>
            ${matchedRows.map(({ item, match, isSwap }) => `
              <tr>
                <td><label class="check-row"><input type="checkbox" class="handoff-cb" /></label></td>
                <td dir="auto">
                  <div class="item-cell-flex">
                    ${match.image_url ? `<img class="item-thumb" src="${esc(match.image_url)}" alt="" loading="lazy" onerror="this.style.display='none'" />` : ""}
                    <div>
                      ${isSwap ? `<span class="badge badge-blue" style="margin-inline-end:0.3rem;">${esc(t("badgeSwap"))}</span>` : ""}
                      ${match.product_url
                        ? `<a href="${esc(match.product_url)}" target="_blank" rel="noopener" style="color:var(--blue);font-weight:600;text-decoration:none;">${esc(match.name)} ↗</a>`
                        : `<strong>${esc(match.name)}</strong>`}
                      ${shouldShowForQuery(item.query, match.name, isSwap) || match.discount_label ? `<div class="muted" style="font-size:0.74rem;">${shouldShowForQuery(item.query, match.name, isSwap) ? `${esc(isSwap ? t("replacedFor") : t("forQuery"))} ${esc(item.query)}` : ""}${shouldShowForQuery(item.query, match.name, isSwap) && match.discount_label ? " · " : ""}${match.discount_label ? esc(match.discount_label) : ""}</div>` : ""}
                    </div>
                  </div>
                </td>
                <td><strong>${ltr(`x${item.quantity}`)}</strong></td>
                <td><strong>${nisIso(match.price_nis * item.quantity)}</strong></td>
              </tr>
            `).join("")}
          </tbody>
        </table>
      </div>
    `;

    $("#fillModalBody").querySelectorAll(".handoff-cb").forEach((cb) => {
      cb.addEventListener("change", () => cb.closest("tr").classList.toggle("checked-item", cb.checked));
    });

    $("#fillModalFoot").innerHTML = `
      <button type="button" class="btn btn-ghost" id="copyChecklistBtn">${esc(t("btnCopyList"))}</button>
      <button type="button" class="btn btn-ghost" id="closeInstantFoot">${esc(t("btnClose"))}</button>
      <a class="btn btn-instant" href="${esc(summary.url)}" target="_blank" rel="noopener">${esc(t("btnOpenPlatformStore", { platform: platLabel }))}</a>
    `;

    $("#closeInstantFoot").addEventListener("click", () => modal.classList.add("hidden"));
    $("#copyChecklistBtn").addEventListener("click", async () => {
      const txt = [
        `${summary.name} (${summary.eta_label || ""}) — ${t("estPrefix")} ${fmtNis(summary.grand_total_nis)}`,
        ...matchedRows.map(({ item, match }) => `- ${match.name} x${item.quantity} (${fmtNis(match.price_nis * item.quantity)}) ${match.product_url || ""}`),
      ].join("\n");
      try {
        await navigator.clipboard.writeText(txt);
        showToast(t("toastChecklistCopied"));
      } catch {
        showToast(t("toastClipboardErr"), true);
      }
    });
  }

  // Add to Shopping List from Search tab results
  document.addEventListener("click", async (e) => {
    const btn = e.target.closest(".add-search-result-btn");
    if (!btn) return;
    const bc = (btn.dataset.srBc || "").trim();
    const name = (btn.dataset.srName || "").trim();
    const brand = (btn.dataset.srBrand || "").trim() || null;
    const q = bc || name;
    if (!q) return;
    try {
      const data = await apiFetch(`/api/catalog/autocomplete?q=${encodeURIComponent(q)}&limit=1`);
      if (data.items && data.items.length) {
        addCatalogProductToList(data.items[0]);
      } else {
        addCatalogProductToList({
          id: bc || `custom:${name}`,
          barcode: bc || null,
          name,
          generic_name: name,
          brand,
          unit: "unit",
          is_produce: false,
          chain_count: 1,
        });
      }
    } catch {
      addCatalogProductToList({
        id: bc || `custom:${name}`,
        barcode: bc || null,
        name,
        generic_name: name,
        brand,
        unit: "unit",
        is_produce: false,
        chain_count: 1,
      });
    }
  });

  async function init() {
    applyStaticTranslations();
    renderShoppingLists();
    const hash = window.location.hash.replace("#", "");
    if (["basket", "instant", "search", "carts", "memory", "chains"].includes(hash)) {
      switchTab(hash);
    }
    loadCatalogStatus();
    await loadChainsAndDiscounts();
    loadInstantVenues();
  }

  init();
})();
