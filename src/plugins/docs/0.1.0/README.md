# Docs

Docs helps an agent answer questions about a Word file, prepare an editable report from a template
and check a revision against the original. Select the document and ask, for example, “Which release
date appears in the plan?” or “Change this week's date to Friday, leave last week's date alone,
and check the revised copy.”

## Connect a Word file in Ash Chat

In the installed Docs plugin, choose **Connect Local Word Document…**. Choose a file in the system picker. Ash opens the Word preview and the conversation for that file. Ask for a revision such as “Move this week's deadline to Friday and leave the previous week alone.”

The host edits the working copy shown in the preview. Typing, undo and redo autosave after a short pause. A successful chat edit immediately saves the whole working copy to the original file. To preserve the original, save a separate copy and open it before requesting edits. If another app changes the file while unsaved changes exist, resolve the conflict by reloading or saving a separate copy. Close the editor to end access through this binding.

New Docs drafts remain editable in Chat. Export a draft to create a separate DOCX.

## Offline reading

The reader works offline and needs no account. It reads one file at a time. Creating, editing,
rendering and saving files require a writing or conversion tool supplied and authorized by the host.
A host with only the reader can answer questions and propose changes. In a conversation bound to
an editor, the host determines whether editing and export are available.

## What is read

The local reader opens the selected DOCX with the process user's filesystem access. Use a trusted
host that approves the file path and restricts filesystem access. A file on another machine or a
chat attachment must first be available on the reader's machine. The reader returns selected text
to the host, which may share it with its model. It does not write files, follow document links,
run macros, download dependencies or contact a service.

The reader reports body paragraphs and simple table rows in document order. Paragraph and table
numbers are one-based. Tabs separate cells. Results exclude headers, footers, notes, comments,
nested tables and visual layout. Text with revisions needs separate review. A successful read
does not establish that formatting survived or that pagination matches Word.

## Host integration

The `marketplace/docs` plugin provides the `docs` Skill, a `local-docx` connector for hosts with a native document editor, and a separate read-only stdio MCP server. The connector uses the host's picker and bound tools. It needs no account or external process. The reader can be used independently on hosts with Python.
The packaged command runs on systems supporting executable Python scripts with Python 3.11+
available as `python3`. No pip packages are needed. Hosts without shebang support, including
native Windows, must be able to explicitly launch the script with Python. This package does not
install an interpreter or change file associations.

`docs_read` accepts an absolute local `path` to a DOCX up to 16 MiB. It handles the standard
WordprocessingML namespace, with UTF-8 `word/document.xml` up to 4 MiB. It returns up to 20 blocks
by default, at most 50 with `limit`, and at most 16,000 text characters per call. A long passage
continues at its character `offset`. Send `next_start` as `start` with the same `expected_sha256`
until `next_start` is null. The digest covers the complete input file. A changed file requires a
fresh read. These are content positions, independent of rendered page numbers.

The executable is read-only. Each request reads a single snapshot and closes the source before
parsing it. There is no persistent document store or background work. Closing the transport ends
the process. Host approvals, cancellation and model data sharing remain with the host.
