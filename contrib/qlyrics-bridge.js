// qlyrics-bridge.js — local loopback bridge for qlyrics <-> Spotify (Spicetify)
(function qlyricsBridge() {
  if (!window.Spicetify || !Spicetify.Platform || !Spicetify.CosmosAsync || !Spicetify.Player) {
    setTimeout(qlyricsBridge, 500);
    return;
  }

  const BASE = "http://127.0.0.1:47123";

  function normTrack(item) {
    if (!item) return null;
    // Unwrap GraphQL track nodes: { item: { data: { ... } } } or { data: { ... } }
    let t = item;
    if (t.item && t.item.data) t = t.item.data;
    else if (t.data) t = t.data;

    const uri = t.uri || "";
    const title = t.name || t.title || "";
    if (!uri || !title || !uri.includes(":track:")) return null;

    let artists = "";
    if (Array.isArray(t.artists)) {
      artists = t.artists.map((a) => a && a.name).filter(Boolean).join(", ");
    } else if (t.artists && Array.isArray(t.artists.items)) {
      artists = t.artists.items
        .map((a) => (a && a.profile && a.profile.name) || (a && a.name))
        .filter(Boolean)
        .join(", ");
    } else if (typeof t.artist === "string") {
      artists = t.artist;
    }

    const album =
      (t.album && t.album.name) ||
      (t.albumOfTrack && t.albumOfTrack.name) ||
      t.albumName ||
      "";
    const durMs = Number(
      t.duration_ms ||
      (t.duration && (t.duration.totalMilliseconds || t.duration.milliseconds)) ||
      (t.trackDuration && t.trackDuration.totalMilliseconds) ||
      t.length ||
      0
    );
    return {
      uri,
      uid: item.uid || t.uid || "",
      title,
      artist: artists,
      album,
      duration: durMs > 0 ? durMs / 1000.0 : 0,
    };
  }

  function extractGqlTracks(res) {
    const out = [];
    const data = (res && res.data) || res || {};
    const sv2 = data.searchV2 || data.search || {};
    const pools = [
      sv2.tracksV2 && sv2.tracksV2.items,
      sv2.tracks && sv2.tracks.items,
      sv2.topResultsV2 && sv2.topResultsV2.itemsV2,
      sv2.topResults && sv2.topResults.items,
      data.tracksV2 && data.tracksV2.items,
    ];
    const seen = new Set();
    for (const pool of pools) {
      if (!Array.isArray(pool)) continue;
      for (const raw of pool) {
        const nt = normTrack(raw);
        if (nt && !seen.has(nt.uri)) {
          seen.add(nt.uri);
          out.push(nt);
        }
      }
    }
    return out;
  }

  async function cmdSearch(payload) {
    const q = String((payload && payload.q) || "").trim();
    if (!q) return { ok: true, tracks: [] };

    const errors = [];

    // 1. Try Spicetify GraphQL search definitions (most reliable in Spotify 1.3.x)
    if (Spicetify.GraphQL && Spicetify.GraphQL.Request && Spicetify.GraphQL.Definitions) {
      const defs = Spicetify.GraphQL.Definitions;
      const candidates = ["searchTracks", "searchDesktop", "searchModalResults"].filter((k) => defs[k]);
      const vars = {
        searchTerm: q,
        offset: 0,
        limit: 25,
        numberOfTopResults: 10,
        includeAudiobooks: false,
        includeArtistHasConcertsField: false,
        includePreReleases: false,
        includeAuthors: false,
      };
      for (const name of candidates) {
        try {
          const res = await Spicetify.GraphQL.Request(defs[name], vars);
          const tracks = extractGqlTracks(res);
          if (tracks.length > 0) {
            return { ok: true, tracks, via: `graphql:${name}` };
          }
          if (res && res.errors && res.errors.length) {
            errors.push(`${name}: ${res.errors[0].message || "gql err"}`);
          }
        } catch (err) {
          errors.push(`${name}: ${String(err)}`);
        }
      }
    }

    // 2. Fallback: CosmosAsync Web API
    try {
      const url = `https://api.spotify.com/v1/search?type=track&limit=25&q=${encodeURIComponent(q)}`;
      let res = await Spicetify.CosmosAsync.get(url);
      if (typeof res === "string") res = JSON.parse(res);
      const items = (res && res.tracks && res.tracks.items) || [];
      if (items.length > 0) {
        return { ok: true, tracks: items.map(normTrack).filter(Boolean), via: "cosmos:v1" };
      }
      if (res && res.error) {
        errors.push(`cosmos: ${res.error.status || ""} ${res.error.message || ""}`);
      } else {
        errors.push(`cosmos empty keys=${Object.keys(res || {}).join(",")}`);
      }
    } catch (err) {
      errors.push(`cosmos: ${String(err)}`);
    }

    return { ok: false, error: errors.join(" | ") || "No results" };
  }

  async function cmdPlayUri(payload) {
    const uri = payload && payload.uri;
    const contextUri = payload && payload.context_uri;
    if (!uri) return { ok: false, error: "Missing uri" };
    if (contextUri) {
      await Spicetify.Player.playUri(contextUri, {}, { skipTo: { uri } });
    } else {
      await Spicetify.Player.playUri(uri);
    }
    return { ok: true };
  }

  function extractDailyMixesFromGql(res) {
    const found = [];
    const seen = new Set();
    const visit = (node) => {
      if (!node || typeof node !== "object") return;
      if (Array.isArray(node)) {
        for (const el of node) visit(el);
        return;
      }
      const uri = node.uri || "";
      const name = node.name || "";
      if (
        typeof uri === "string" &&
        uri.startsWith("spotify:playlist:37i9dQZF1E") &&
        typeof name === "string" &&
        /(daily mix|discover weekly|release radar|daylist|on repeat|repeat rewind)/i.test(name) &&
        !seen.has(uri)
      ) {
        seen.add(uri);
        found.push({
          uri,
          name,
          count: Number(node.totalLength || (node.content && node.content.totalCount) || 0),
          isMix: true,
        });
      }
      for (const k of Object.keys(node)) {
        visit(node[k]);
      }
    };
    visit(res);
    return found;
  }

  async function cmdListPlaylists() {
    const byUri = new Map();
    const addItem = (uri, name, count, isMix) => {
      if (!uri || !uri.includes(":playlist:")) return;
      const existing = byUri.get(uri);
      const mixFlag = Boolean(isMix || uri.startsWith("spotify:playlist:37i9dQZF1E"));
      if (existing) {
        if (!existing.count && count) existing.count = count;
        if (mixFlag) existing.isMix = true;
        return;
      }
      byUri.set(uri, {
        uri,
        name: name || "Untitled",
        count: Number(count || 0),
        isMix: mixFlag,
      });
    };

    // 1. LibraryAPI (includes saved/followed playlists & Daily Mixes)
    try {
      if (Spicetify.Platform.LibraryAPI && Spicetify.Platform.LibraryAPI.getContents) {
        const res = await Spicetify.Platform.LibraryAPI.getContents({ filters: ["Playlists"], limit: 200 });
        for (const it of (res && res.items) || []) {
          if (it && it.uri) {
            addItem(it.uri, it.name, it.totalLength || it.length || 0, false);
          }
        }
      }
    } catch (_e) {}

    // 2. RootlistAPI (user-created & folder playlists)
    try {
      if (Spicetify.Platform.RootlistAPI && Spicetify.Platform.RootlistAPI.getContents) {
        const res = await Spicetify.Platform.RootlistAPI.getContents({ flattenTree: true });
        for (const it of (res && res.items) || []) {
          if (it && it.type === "playlist" && it.uri) {
            addItem(it.uri, it.name, it.totalLength || it.length || 0, false);
          }
        }
      }
    } catch (_e) {}

    // 3. Fallback: Web API /me/playlists
    if (byUri.size === 0) {
      try {
        let res = await Spicetify.CosmosAsync.get("https://api.spotify.com/v1/me/playlists?limit=50");
        if (typeof res === "string") res = JSON.parse(res);
        for (const it of (res && res.items) || []) {
          if (it && it.uri) {
            addItem(it.uri, it.name, (it.tracks && it.tracks.total) || 0, false);
          }
        }
      } catch (_e) {}
    }

    // 4. Fetch personalized Daily Mixes / Made For You (GraphQL home + search)
    const hasDailyMix = Array.from(byUri.values()).some((p) => /^daily mix \d+/i.test(p.name));
    if (!hasDailyMix && Spicetify.GraphQL && Spicetify.GraphQL.Request && Spicetify.GraphQL.Definitions) {
      const defs = Spicetify.GraphQL.Definitions;
      const homeKeys = Object.keys(defs).filter((k) => /^(home|madeForYou|browsePage)/i.test(k));
      for (const key of homeKeys) {
        try {
          const vars = key === "browsePage"
            ? { uri: "spotify:section:0JQ5DAnM3wGh0gz1MXnu3C" }
            : { timeZone: Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC", sp_t: "", facet: "", sectionItemsLimit: 20 };
          const res = await Spicetify.GraphQL.Request(defs[key], vars);
          for (const mix of extractDailyMixesFromGql(res)) {
            addItem(mix.uri, mix.name, mix.count, true);
          }
        } catch (_e) {}
      }
      // Also try GraphQL search for "Daily Mix"
      const sKeys = ["searchDesktop", "searchModalResults"].filter((k) => defs[k]);
      for (const key of sKeys) {
        try {
          const res = await Spicetify.GraphQL.Request(defs[key], {
            searchTerm: "Daily Mix",
            offset: 0,
            limit: 20,
            numberOfTopResults: 10,
            includeAudiobooks: false,
            includeArtistHasConcertsField: false,
            includePreReleases: false,
            includeAuthors: false,
          });
          for (const mix of extractDailyMixesFromGql(res)) {
            addItem(mix.uri, mix.name, mix.count, true);
          }
        } catch (_e) {}
      }
    }

    // 5. Fallback: made-for-you via Web API browse/search
    const stillNoMix = !Array.from(byUri.values()).some((p) => /^daily mix \d+/i.test(p.name));
    if (stillNoMix) {
      try {
        let res = await Spicetify.CosmosAsync.get(
          `https://api.spotify.com/v1/search?type=playlist&limit=20&q=${encodeURIComponent("Daily Mix")}`
        );
        if (typeof res === "string") res = JSON.parse(res);
        for (const it of (res && res.playlists && res.playlists.items) || []) {
          if (
            it &&
            it.uri &&
            it.uri.startsWith("spotify:playlist:37i9dQZF1E") &&
            /^daily mix \d+/i.test(it.name || "")
          ) {
            addItem(it.uri, it.name, (it.tracks && it.tracks.total) || 0, true);
          }
        }
      } catch (_e) {}
    }

    // Sort: Daily Mixes & Made For You first, then user playlists alphabetically
    const playlists = Array.from(byUri.values()).sort((a, b) => {
      if (a.isMix !== b.isMix) return a.isMix ? -1 : 1;
      return a.name.localeCompare(b.name, undefined, { numeric: true, sensitivity: "base" });
    });
    return { ok: true, playlists };
  }

  async function cmdListPlaylistTracks(payload) {
    const uri = payload && payload.uri;
    if (!uri) return { ok: false, error: "Missing playlist uri" };
    try {
      if (Spicetify.Platform.PlaylistAPI && Spicetify.Platform.PlaylistAPI.getContents) {
        const res = await Spicetify.Platform.PlaylistAPI.getContents(uri, { limit: 200 });
        const items = (res && res.items) || [];
        return { ok: true, tracks: items.map(normTrack).filter(Boolean) };
      }
    } catch (_e) {
      // Fallback below
    }
    const parts = uri.split(":");
    const pid = parts[parts.length - 1];
    let res = await Spicetify.CosmosAsync.get(`https://api.spotify.com/v1/playlists/${pid}/tracks?limit=100`);
    if (typeof res === "string") res = JSON.parse(res);
    const items = (res && res.items) || [];
    return { ok: true, tracks: items.map((x) => normTrack(x && x.track)).filter(Boolean) };
  }

  async function cmdCreatePlaylist(payload) {
    const name = String((payload && payload.name) || "").trim();
    const seedUri = payload && payload.seed_uri;
    if (!name) return { ok: false, error: "Missing name" };
    const newUri = await Spicetify.Platform.RootlistAPI.createPlaylist(name, { before: "start" });
    if (seedUri && newUri && Spicetify.Platform.PlaylistAPI && Spicetify.Platform.PlaylistAPI.add) {
      await Spicetify.Platform.PlaylistAPI.add(newUri, [seedUri], { after: "end" });
    }
    return { ok: true, uri: newUri || "" };
  }

  async function cmdAddToPlaylist(payload) {
    const uri = payload && payload.uri;
    const trackUri = payload && payload.track_uri;
    if (!uri || !trackUri) return { ok: false, error: "Missing uri/track_uri" };
    await Spicetify.Platform.PlaylistAPI.add(uri, [trackUri], { after: "end" });
    return { ok: true };
  }

  async function cmdRemoveFromPlaylist(payload) {
    const uri = payload && payload.uri;
    const trackUri = payload && payload.track_uri;
    const uid = payload && payload.uid;
    if (!uri || !trackUri) return { ok: false, error: "Missing uri/track_uri" };
    await Spicetify.Platform.PlaylistAPI.remove(uri, [{ uri: trackUri, uid: uid || "" }]);
    return { ok: true };
  }

  async function cmdDeletePlaylist(payload) {
    const uri = payload && payload.uri;
    if (!uri) return { ok: false, error: "Missing uri" };
    await Spicetify.Platform.RootlistAPI.remove([{ uri }]);
    return { ok: true };
  }

  async function cmdPlayPlaylist(payload) {
    const uri = payload && payload.uri;
    const trackUri = payload && payload.track_uri;
    if (!uri) return { ok: false, error: "Missing uri" };
    if (trackUri) {
      await Spicetify.Player.playUri(uri, {}, { skipTo: { uri: trackUri } });
    } else {
      await Spicetify.Player.playUri(uri);
    }
    return { ok: true };
  }

  function readShuffleState() {
    const api = Spicetify.Platform && Spicetify.Platform.PlayerAPI;
    const state = api && (api._state || (typeof api.getState === "function" ? api.getState() : null));
    if (!state) return null;
    const ctx = state.context || {};
    const meta = ctx.metadata || {};
    const isSmart = Boolean(state.smartShuffle || meta.enhanced_context === "true");
    const mode = isSmart ? "smart" : state.shuffle === true ? "shuffle" : "off";
    const canSmart = Boolean(isSmart || (state.restrictions && state.restrictions.canToggleSmartShuffle));
    return {
      mode,
      can_smart: canSmart,
      context_uri: ctx.uri || "",
    };
  }

  async function cmdGetShuffleState() {
    const info = readShuffleState();
    if (!info) return { ok: false, error: "No player state" };
    return { ok: true, ...info };
  }

  async function cmdSetShuffleMode(payload) {
    const target = String((payload && payload.mode) || "");
    if (!["off", "shuffle", "smart"].includes(target)) {
      return { ok: false, error: `Invalid shuffle mode: ${target}` };
    }
    const current = readShuffleState();
    const canSmart = current ? current.can_smart : false;
    const contextUri = current ? current.context_uri : "";

    if (target === "smart" && !canSmart) {
      await Spicetify.Player.setShuffle(true);
      return { ok: true, mode: "shuffle", can_smart: false, fallback: true };
    }

    const modeNum = target === "smart" ? 2 : target === "shuffle" ? 1 : 0;
    try {
      const shuffleApi = Spicetify.Platform && Spicetify.Platform.ShuffleAPI;
      if (shuffleApi && typeof shuffleApi.setShuffle === "function" && contextUri) {
        await shuffleApi.setShuffle(contextUri, modeNum);
        return { ok: true, mode: target, can_smart: canSmart };
      }

      const api = Spicetify.Platform && Spicetify.Platform.PlayerAPI;
      const ctxPlayer = api && api._contextPlayer;
      if (ctxPlayer && typeof ctxPlayer.setOptions === "function") {
        const res = await ctxPlayer.setOptions({
          shufflingContext: { value: target !== "off" },
          modes: { context_enhancement: target === "smart" ? "RECOMMENDATION" : "NONE" },
        });
        if (res && typeof res.error === "number" && res.error !== 0) {
          throw new Error(`setOptions failed: ${res.error} ${res.reasons || ""}`);
        }
        const isCollection = /^spotify:(?:user:[^:]+:)?collection(?::tracks)?$/.test(contextUri) || contextUri === "spotify:playlist:37i9dQZF1F5p3rmiWPIYgZ";
        if (isCollection && typeof api.updateContext === "function" && (target === "smart" || (current && current.mode === "smart"))) {
          try {
            const url = target === "smart"
              ? "context://spotify:playlist:37i9dQZF1F5p3rmiWPIYgZ?spotify-apply-lenses=enhance"
              : `context://${contextUri}`;
            await api.updateContext(null, { uri: contextUri, url });
          } catch (_e) {}
        }
        return { ok: true, mode: target, can_smart: canSmart };
      }
    } catch (_err) {
      // Fall through to plain shuffle fallback
    }

    await Spicetify.Player.setShuffle(target !== "off");
    return {
      ok: true,
      mode: target === "off" ? "off" : "shuffle",
      can_smart: false,
      fallback: target === "smart",
    };
  }

  async function cmdGetQueue() {
    const q = Spicetify.Queue;
    const api = Spicetify.Platform && Spicetify.Platform.PlayerAPI;
    const state = api && (api._state || (typeof api.getState === "function" ? api.getState() : null));
    const rawList = (q && Array.isArray(q.nextTracks) && q.nextTracks)
      || (state && Array.isArray(state.nextTracks) && state.nextTracks)
      || [];
    const tracks = [];
    for (const item of rawList) {
      if (!item || tracks.length >= 50) continue;
      const t = item.contextTrack || item;
      const meta = t.metadata || item.metadata || {};
      const uri = t.uri || "";
      const title = meta.title || t.name || "";
      if (!uri || !title) continue;
      const artist = meta.artist_name || meta.artist || t.artist || "";
      const album = meta.album_title || meta.album || t.album || "";
      const isRec = meta.is_recommendation === true || meta.is_recommendation === "true";
      const isQueued = item.provider === "queue" || meta.is_queued === true || meta.is_queued === "true";
      tracks.push({
        uri,
        uid: t.uid || item.uid || "",
        title,
        artist,
        album,
        is_recommendation: isRec,
        is_queued: isQueued,
      });
    }
    return { ok: true, tracks };
  }

  async function cmdPlayQueueItem(payload) {
    const uri = payload && payload.uri;
    const uid = (payload && payload.uid) || "";
    if (!uri) return { ok: false, error: "Missing uri" };
    const api = Spicetify.Platform && Spicetify.Platform.PlayerAPI;
    if (api && typeof api.skipToNext === "function") {
      try {
        await api.skipToNext({ uri, uid });
        return { ok: true };
      } catch (_e) {}
    }
    if (api && typeof api.skipTo === "function") {
      try {
        await api.skipTo({ uri, uid });
        return { ok: true };
      } catch (_e) {}
    }
    await Spicetify.Player.playUri(uri);
    return { ok: true };
  }

  async function cmdRemoveQueueItem(payload) {
    const uri = payload && payload.uri;
    const uid = (payload && payload.uid) || "";
    if (!uri) return { ok: false, error: "Missing uri" };
    const api = Spicetify.Platform && Spicetify.Platform.PlayerAPI;
    const items = [{ uri, uid }];
    if (api && typeof api.removeFromQueue === "function") {
      await api.removeFromQueue(items);
      return { ok: true };
    }
    if (typeof Spicetify.removeFromQueue === "function") {
      await Spicetify.removeFromQueue(items);
      return { ok: true };
    }
    return { ok: false, error: "removeFromQueue unavailable" };
  }

  async function cmdDebug() {
    const gqlKeys = (Spicetify.GraphQL && Spicetify.GraphQL.Definitions)
      ? Object.keys(Spicetify.GraphQL.Definitions).filter((k) => /search/i.test(k))
      : [];
    return { ok: true, gqlSearchKeys: gqlKeys };
  }

  const HANDLERS = {
    ping: async () => ({ ok: true, connected: true }),
    debug: cmdDebug,
    search: cmdSearch,
    play_uri: cmdPlayUri,
    list_playlists: cmdListPlaylists,
    list_playlist_tracks: cmdListPlaylistTracks,
    create_playlist: cmdCreatePlaylist,
    add_to_playlist: cmdAddToPlaylist,
    remove_from_playlist: cmdRemoveFromPlaylist,
    delete_playlist: cmdDeletePlaylist,
    play_playlist: cmdPlayPlaylist,
    get_shuffle_state: cmdGetShuffleState,
    set_shuffle_mode: cmdSetShuffleMode,
    get_queue: cmdGetQueue,
    play_queue_item: cmdPlayQueueItem,
    remove_queue_item: cmdRemoveQueueItem,
  };

  async function loop() {
    while (true) {
      try {
        const resp = await fetch(`${BASE}/poll`, { method: "GET" });
        if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        const cmd = await resp.json();
        if (!cmd || !cmd.id) continue;
        let result;
        const fn = HANDLERS[cmd.action];
        if (!fn) {
          result = { ok: false, error: `Unknown action: ${cmd.action}` };
        } else {
          try {
            result = await fn(cmd.payload || {});
          } catch (err) {
            result = { ok: false, error: String(err) };
          }
        }
        await fetch(`${BASE}/reply`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ id: cmd.id, result }),
        });
      } catch (_err) {
        await new Promise((r) => setTimeout(r, 2500));
      }
    }
  }

  loop();
})();
