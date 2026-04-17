#!/usr/bin/osascript -l JavaScript

ObjC.import("Foundation");

function logError(message) {
  $.NSFileHandle.fileHandleWithStandardError.writeData(
    $(String(message) + "\n").dataUsingEncoding($.NSUTF8StringEncoding)
  );
}

function safeCall(fn, fallback, context) {
  try {
    return fn();
  } catch (error) {
    if (context) {
      logError(context + ": " + error);
    }
    return fallback;
  }
}

function nowMs() {
  return Date.now();
}

function folderPath(folder) {
  const parts = [safeCall(() => folder.name(), "Untitled Folder", "folder.name")];
  let current = safeCall(() => folder.container(), null, "folder.container");
  while (current && typeof current.name === "function") {
    parts.unshift(safeCall(() => current.name(), "Unknown", "container.name"));
    current = safeCall(
      () => (typeof current.container === "function" ? current.container() : null),
      null,
      "container.container"
    );
  }
  return parts.slice(1);
}

function accountNameForFolder(folder) {
  let current = safeCall(() => folder.container(), null, "folder.container");
  let accountName = "Unknown Account";
  while (current && typeof current.name === "function") {
    accountName = safeCall(() => current.name(), accountName, "container.name");
    current = safeCall(
      () => (typeof current.container === "function" ? current.container() : null),
      null,
      "container.container"
    );
  }
  return accountName;
}

function buildPreviewRows(account, folderFilter, countNotes) {
  const folderIds = safeCall(() => account.folders.id(), [], "folders.id");
  const folderNames = safeCall(() => account.folders.name(), [], "folders.name");
  const containerIds = safeCall(
    () => account.folders.container.id(),
    [],
    "folders.container.id"
  );
  const accountId = safeCall(() => account.id(), "", "account.id");
  const rowsById = {};
  const order = [];

  for (let i = 0; i < folderIds.length; i += 1) {
    const folderId = folderIds[i];
    rowsById[folderId] = {
      id: folderId,
      name: folderNames[i] || "Untitled Folder",
      parent_id: containerIds[i] === accountId ? null : containerIds[i],
      path: null,
      note_count: 0,
      locked_note_count: 0,
      attachment_count: 0,
    };
    order.push(folderId);
  }

  function resolvePath(folderId, stack) {
    const row = rowsById[folderId];
    if (!row) {
      return [];
    }
    if (row.path) {
      return row.path;
    }
    if (stack[folderId]) {
      return [row.name];
    }
    stack[folderId] = true;
    const parentPath = row.parent_id ? resolvePath(row.parent_id, stack) : [];
    row.path = parentPath.concat([row.name]);
    delete stack[folderId];
    return row.path;
  }

  const rows = [];
  for (let i = 0; i < order.length; i += 1) {
    const row = rowsById[order[i]];
    row.path = resolvePath(row.id, {});
    if (!folderFilter || row.path.join("/") === folderFilter) {
      rows.push({
      id: row.id,
      path: row.path,
      note_count: countNotes
        ? safeCall(
            () =>
              Application("/System/Applications/Notes.app").folders.byId(row.id).notes().length,
            null,
            "folder.notes.count"
          )
        : null,
      });
    }
  }
  return rows;
}

function sanitizeFilename(name) {
  return (name || "attachment").replace(/[/:*?"<>|]/g, "-");
}

function createManagedStagingRoot() {
  const fileManager = $.NSFileManager.defaultManager;
  const base = $.NSTemporaryDirectory().js + "/notes-export-staging";
  fileManager.createDirectoryAtPathWithIntermediateDirectoriesAttributesError(
    $(base),
    true,
    null,
    null
  );
  const root = base + "/" + $.NSUUID.UUID().UUIDString.js;
  fileManager.createDirectoryAtPathWithIntermediateDirectoriesAttributesError(
    $(root),
    true,
    null,
    null
  );
  return root;
}

function saveAttachmentToStaging(attachment) {
  const root = createManagedStagingRoot();
  const target = root + "/" + sanitizeFilename(attachment.name() || attachment.id());
  attachment.save({ in: Path(target) });
  return { path: target, root: root };
}

function saveBodyHtmlToStaging(bodyHtml) {
  const root = createManagedStagingRoot();
  const target = root + "/body.html";
  $(String(bodyHtml || "")).writeToFileAtomicallyEncodingError(
    $(target),
    true,
    $.NSUTF8StringEncoding,
    null
  );
  return { path: target, root: root };
}

function collectAttachments(note, profileEnabled) {
  const started = profileEnabled ? nowMs() : 0;
  const listStarted = profileEnabled ? nowMs() : 0;
  const attachments = safeCall(() => note.attachments(), [], "note.attachments");
  const attachmentListMs = profileEnabled ? nowMs() - listStarted : 0;
  const rows = [];
  let attachmentStageMs = 0;
  for (let i = 0; i < attachments.length; i += 1) {
    const attachment = attachments[i];
    const filename = safeCall(
      () => attachment.name() || attachment.id(),
      "attachment",
      "attachment.name"
    );
    const saveStarted = profileEnabled ? nowMs() : 0;
    const sourcePath = safeCall(
      () => saveAttachmentToStaging(attachment),
      null,
      "attachment.save"
    );
    if (!sourcePath) {
      continue;
    }
    if (profileEnabled) {
      attachmentStageMs += nowMs() - saveStarted;
    }
    rows.push({
      id: safeCall(() => attachment.id(), "", "attachment.id"),
      filename: filename,
      source_path: sourcePath.path,
      managed_source: true,
      managed_root: sourcePath.root,
      content_id: safeCall(
        () => attachment.contentIdentifier(),
        "",
        "attachment.contentIdentifier"
      ),
      url: safeCall(() => attachment.URL(), "", "attachment.URL"),
      is_image: /\.(png|jpe?g|gif|heic|webp)$/i.test(filename),
    });
  }
  return {
    attachments: rows,
    profile: profileEnabled
      ? {
          attachment_count: rows.length,
          attachment_list_ms: attachmentListMs,
          attachment_stage_ms: attachmentStageMs,
          duration_ms: nowMs() - started,
        }
      : null,
  };
}

function buildNotePayload(note, noteMetadata, context, profileEnabled, includePlaintext) {
  return safeCall(
    () => {
      const bodyStarted = profileEnabled ? nowMs() : 0;
      const bodyHtml = note.body();
      const bodyMs = profileEnabled ? nowMs() - bodyStarted : 0;
      const bodySource = safeCall(
        () => saveBodyHtmlToStaging(bodyHtml),
        null,
        "body_html.save"
      );

      let plaintext = "";
      let plaintextMs = 0;
      if (includePlaintext) {
        const plaintextStarted = profileEnabled ? nowMs() : 0;
        plaintext = note.plaintext();
        plaintextMs = profileEnabled ? nowMs() - plaintextStarted : 0;
      }

      const attachmentsResult = collectAttachments(note, profileEnabled);
      return {
        payload: {
          id: noteMetadata.id,
          account: noteMetadata.account,
          folder_path: noteMetadata.folder_path,
          title: noteMetadata.title,
          body_html: bodySource ? "" : bodyHtml,
          body_html_path: bodySource ? bodySource.path : null,
          managed_body_html: Boolean(bodySource),
          managed_body_html_root: bodySource ? bodySource.root : null,
          plaintext: plaintext,
          locked: noteMetadata.locked,
          attachments: attachmentsResult.attachments,
        },
        profile: profileEnabled
          ? {
              body_ms: bodyMs,
              plaintext_ms: plaintextMs,
              attachment_count: attachmentsResult.profile.attachment_count,
              attachment_stage_ms: attachmentsResult.profile.attachment_stage_ms,
            }
          : null,
      };
    },
    profileEnabled ? { payload: null, profile: null } : null,
    context
  );
}

function fetchNoteById(noteId, Notes, profileEnabled, noteSummary, includePlaintext) {
  const started = profileEnabled ? nowMs() : 0;
  const notesApp = Notes || Application("/System/Applications/Notes.app");
  const lookupStarted = profileEnabled ? nowMs() : 0;
  const note = safeCall(() => notesApp.notes.byId(noteId), null, "notes.byId");
  const noteLookupMs = profileEnabled ? nowMs() - lookupStarted : 0;
  if (!note) {
    throw new Error("Note not found: " + noteId);
  }
  let accountName = noteSummary && noteSummary.account ? noteSummary.account : null;
  let path = noteSummary && Array.isArray(noteSummary.folder_path) ? noteSummary.folder_path : null;
  if (!accountName || !path) {
    const folder = safeCall(() => note.container(), null, "note.container");
    if (!folder) {
      throw new Error("Note has no folder: " + noteId);
    }
    if (!accountName) {
      accountName = accountNameForFolder(folder);
    }
    if (!path) {
      path = folderPath(folder);
    }
  }
  const noteMetadata = {
    id: noteSummary && noteSummary.id ? noteSummary.id : note.id(),
    account: accountName,
    folder_path: path,
    title: noteSummary && noteSummary.title ? noteSummary.title : note.name(),
    locked:
      noteSummary && Object.prototype.hasOwnProperty.call(noteSummary, "locked")
        ? Boolean(noteSummary.locked)
        : note.passwordProtected(),
  };
  const noteResult = buildNotePayload(
    note,
    noteMetadata,
    "export.note.fetch",
    profileEnabled,
    includePlaintext
  );
  if (!profileEnabled) {
    return noteResult ? noteResult.payload : null;
  }
  if (!noteResult || !noteResult.payload) {
    return {
      note: null,
      profile: {
        mode: "export-note",
        duration_ms: nowMs() - started,
        note_count: 0,
        attachment_count: 0,
        metadata_ms: 0,
        note_lookup_ms: noteLookupMs,
        body_ms: 0,
        plaintext_ms: 0,
        attachment_list_ms: 0,
        attachment_stage_ms: 0,
      },
    };
  }
  const durationMs = nowMs() - started;
  const bodyMs = noteResult.profile ? noteResult.profile.body_ms : 0;
  const plaintextMs = noteResult.profile ? noteResult.profile.plaintext_ms : 0;
  const attachmentListMs = noteResult.profile ? noteResult.profile.attachment_list_ms : 0;
  const attachmentStageMs = noteResult.profile ? noteResult.profile.attachment_stage_ms : 0;
  return {
    note: noteResult.payload,
    profile: {
      mode: "export-note",
      duration_ms: durationMs,
      note_count: 1,
      attachment_count: noteResult.profile ? noteResult.profile.attachment_count : 0,
      metadata_ms: Math.max(
        0,
        durationMs - noteLookupMs - bodyMs - plaintextMs - attachmentListMs - attachmentStageMs
      ),
      note_lookup_ms: noteLookupMs,
      body_ms: bodyMs,
      plaintext_ms: plaintextMs,
      attachment_list_ms: attachmentListMs,
      attachment_stage_ms: attachmentStageMs,
    },
  };
}

function fetchNotesByIds(noteIds, profileEnabled, summariesById, includePlaintext) {
  const started = profileEnabled ? nowMs() : 0;
  const Notes = Application("/System/Applications/Notes.app");
  const rows = [];
  const aggregate = {
    attachment_count: 0,
    metadata_ms: 0,
    note_lookup_ms: 0,
    body_ms: 0,
    plaintext_ms: 0,
    attachment_list_ms: 0,
    attachment_stage_ms: 0,
  };
  for (let i = 0; i < noteIds.length; i += 1) {
    const summary = summariesById[noteIds[i]] || null;
    const result = fetchNoteById(noteIds[i], Notes, profileEnabled, summary, includePlaintext);
    if (!profileEnabled) {
      rows.push(result);
      continue;
    }
    rows.push(result.note);
    aggregate.attachment_count += result.profile.attachment_count;
    aggregate.metadata_ms += result.profile.metadata_ms;
    aggregate.note_lookup_ms += result.profile.note_lookup_ms;
    aggregate.body_ms += result.profile.body_ms;
    aggregate.plaintext_ms += result.profile.plaintext_ms;
    aggregate.attachment_list_ms += result.profile.attachment_list_ms;
    aggregate.attachment_stage_ms += result.profile.attachment_stage_ms;
  }
  if (!profileEnabled) {
    return rows;
  }
  return {
    notes: rows,
    profile: {
      mode: "export-notes",
      duration_ms: nowMs() - started,
      note_count: rows.length,
      attachment_count: aggregate.attachment_count,
      metadata_ms: aggregate.metadata_ms,
      note_lookup_ms: aggregate.note_lookup_ms,
      body_ms: aggregate.body_ms,
      plaintext_ms: aggregate.plaintext_ms,
      attachment_list_ms: aggregate.attachment_list_ms,
      attachment_stage_ms: aggregate.attachment_stage_ms,
    },
  };
}

function listNotesForAccount(account, folderFilter) {
  const folderRows = buildPreviewRows(account, null, false);
  const rows = [];
  const accountName = safeCall(() => account.name(), "Unknown Account", "account.name");
  const targetRows = folderFilter
    ? folderRows.filter(row => row.path.join("/") === folderFilter)
    : folderRows;

  for (let i = 0; i < targetRows.length; i += 1) {
    const targetRow = targetRows[i];
    const folder = safeCall(
      () => Application("/System/Applications/Notes.app").folders.byId(targetRow.id),
      null,
      "folder.byId"
    );
    if (!folder) {
      continue;
    }
    const noteRefs = folder.notes;
    const noteIds = safeCall(() => noteRefs.id(), [], "folder.notes.list.id");
    const noteNames = safeCall(() => noteRefs.name(), [], "folder.notes.list.name");
    const lockedFlags = safeCall(
      () => noteRefs.passwordProtected(),
      [],
      "folder.notes.list.locked"
    );
    if (noteIds.length > 0 && noteIds.length === noteNames.length && noteIds.length === lockedFlags.length) {
      for (let j = 0; j < noteIds.length; j += 1) {
        rows.push({
          id: noteIds[j],
          account: accountName,
          folder_path: targetRow.path,
          title: noteNames[j] || "Untitled",
          locked: Boolean(lockedFlags[j]),
        });
      }
      continue;
    }

    const noteObjects = safeCall(() => folder.notes(), [], "folder.notes.list.fallback.objects");
    if (!noteObjects) {
      continue;
    }
    for (let j = 0; j < noteObjects.length; j += 1) {
        const note = noteObjects[j];
        rows.push(
          safeCall(
            () => ({
              id: note.id(),
              account: accountName,
              folder_path: targetRow.path,
              title: note.name(),
              locked: note.passwordProtected(),
            }),
            null,
            "folder.notes.list.fallback"
          )
        );
    }
  }
  return rows.filter(Boolean);
}

function run(argv) {
  const args = argv || [];
  const mode = args.length > 0 ? args[0] : "preview";
  let accountFilter = null;
  let countNotes = false;
  let includePlaintext = false;
  let profile = false;
  let folderFilter = null;
  let noteId = null;
  const noteIds = [];
  let summariesJson = null;

  for (let i = 1; i < args.length; i += 1) {
    if (args[i] === "--count-notes") {
      countNotes = true;
      continue;
    }
    if (args[i] === "--include-plaintext") {
      includePlaintext = true;
      continue;
    }
    if (args[i] === "--profile") {
      profile = true;
      continue;
    }
    if (args[i] === "--summaries-json" && i + 1 < args.length) {
      summariesJson = args[i + 1];
      i += 1;
      continue;
    }
    if (args[i] === "--account" && i + 1 < args.length) {
      accountFilter = args[i + 1];
      i += 1;
      continue;
    }
    if (args[i] === "--folder" && i + 1 < args.length) {
      folderFilter = args[i + 1];
      i += 1;
      continue;
    }
    if (args[i] === "--note-id" && i + 1 < args.length) {
      noteId = args[i + 1];
      noteIds.push(noteId);
      i += 1;
    }
  }
  const Notes = Application("/System/Applications/Notes.app");
  Notes.includeStandardAdditions = true;
  const summaries = summariesJson ? JSON.parse(summariesJson) : [];
  const summariesById = {};
  for (let i = 0; i < summaries.length; i += 1) {
    summariesById[summaries[i].id] = summaries[i];
  }
  let accounts = Notes.accounts();
  if (accountFilter) {
    accounts = accounts.filter(account => account.name() === accountFilter);
  }

  if (mode === "preview") {
    const previewAccounts = [];
    for (let i = 0; i < accounts.length; i += 1) {
      const account = accounts[i];
      previewAccounts.push({
        name: safeCall(() => account.name(), "Unknown Account", "account.name"),
        folders: buildPreviewRows(account, folderFilter, countNotes),
      });
    }
    return JSON.stringify({ accounts: previewAccounts });
  }

  if (mode === "export-list") {
    const started = profile ? nowMs() : 0;
    let notes = [];
    for (let i = 0; i < accounts.length; i += 1) {
      notes = notes.concat(listNotesForAccount(accounts[i], folderFilter));
    }
    if (profile) {
      const foldersSeen = {};
      for (let i = 0; i < notes.length; i += 1) {
        const key = notes[i].account + "/" + notes[i].folder_path.join("/");
        foldersSeen[key] = true;
      }
      return JSON.stringify({
        notes: notes,
        profile: {
          mode: "export-list",
          duration_ms: nowMs() - started,
          folder_count: Object.keys(foldersSeen).length,
          note_count: notes.length,
        },
      });
    }
    return JSON.stringify({ notes: notes });
  }

  if (mode === "export-note") {
    const result = fetchNoteById(
      noteId,
      null,
      profile,
      summariesById[noteId] || null,
      includePlaintext
    );
    if (profile) {
      return JSON.stringify(result);
    }
    return JSON.stringify({ note: result });
  }

  if (mode === "export-notes") {
    const result = fetchNotesByIds(noteIds, profile, summariesById, includePlaintext);
    if (profile) {
      return JSON.stringify(result);
    }
    return JSON.stringify({ notes: result });
  }

  throw new Error("Unsupported mode: " + mode);
}
