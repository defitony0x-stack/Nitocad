/* NitoCAD frontend config. One place for the backend address.
   Every page that talks to the backend reads window.NITOCAD_CONFIG.apiBase.
   To point the site at a different Railway service, change the default below.
   For a quick test without redeploying, run this in the browser console:
     localStorage.setItem('nitocad_api_base', 'https://your-service.up.railway.app')
   and clear it with localStorage.removeItem('nitocad_api_base'). */
(function () {
  "use strict";
  var DEFAULT_API_BASE = "https://nitocad-production-2d4a4667.up.railway.app";
  var base = DEFAULT_API_BASE;
  try {
    var override = localStorage.getItem("nitocad_api_base");
    if (override) base = override;
  } catch (e) { /* storage blocked, use the default */ }
  window.NITOCAD_CONFIG = { apiBase: base.replace(/\/+$/, "") };

})();
