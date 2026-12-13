"""Files tool group for Winny (Section 7.3 & Phase 4).

Tools:
- search_files: Fast recursive search by name/pattern
- read_file: Text, code, Markdown, and PDF extraction via pypdf
- file_info: Detailed metadata (size, timestamps, type, permissions)
- create_folder: Create directory safely
- write_file: Write text content with automatic undo snapshot
- append_file: Append text to file with automatic undo snapshot
- copy_path: Copy file or folder safely
- move_path: Move file or folder with undo tracking
- rename_path: Rename file or folder with undo tracking
- delete_path: Safe delete to Windows Recycle Bin via send2trash
- open_path: Open file or folder with default Windows application (os.startfile)
- zip_path: Compress file or folder to .zip
- unzip_path: Extract .zip archive to target directory
"""

from datetime import datetime
import fnmatch
import os
from pathlib import Path
import shutil
from typing import Any, Dict, List, Optional
import zipfile

from pydantic import BaseModel, Field
import send2trash
import structlog
import pypdf

from safety.undo import undo_manager
from tools.registry import BaseTool
from tools.starter import resolve_system_path, set_last_active_path, get_last_active_path

logger = structlog.get_logger("winny.tools.files")


# ============================================================================
# 1. search_files
# ============================================================================


class SearchFilesInput(BaseModel):
    query: str = Field(description="Search term or wildcard pattern (e.g. '*.pdf', 'invoice', 'report*')")
    directory: Optional[str] = Field(
        default=None,
        description="Directory or drive to search in. Defaults to the active folder or 'downloads'. Supports 'D:\\', 'd drive', 'desktop', 'documents', '~', or custom path.",
    )
    max_results: int = Field(default=25, description="Maximum number of matching files to return (default 25)")


class SearchFilesTool(BaseTool):
    name = "search_files"
    description = (
        "Search for files and folders by name or wildcard pattern (*.pdf, invoice*, etc.) "
        "in a specified directory. Returns matching names, paths, sizes, and modified dates."
    )
    tier = "T0"
    input_model = SearchFilesInput

    async def run(self, query: str, directory: Optional[str] = "downloads", max_results: int = 25) -> Dict[str, Any]:
        try:
            base_dir = resolve_system_path(directory)
            if not base_dir.exists() or not base_dir.is_dir():
                return {"ok": False, "data": None, "error": f"Search directory '{base_dir}' does not exist."}

            results: List[Dict[str, Any]] = []
            pattern = query.lower()
            if not any(c in pattern for c in ("*", "?", "[")):
                pattern = f"*{pattern}*"

            for root, dirs, files in os.walk(base_dir):
                # Check directories
                for d in dirs:
                    if fnmatch.fnmatch(d.lower(), pattern):
                        full_p = Path(root) / d
                        results.append({
                            "name": d,
                            "path": str(full_p),
                            "is_dir": True,
                            "size_bytes": 0,
                        })
                        if len(results) >= max_results:
                            break

                if len(results) >= max_results:
                    break

                # Check files
                for f in files:
                    if fnmatch.fnmatch(f.lower(), pattern):
                        full_p = Path(root) / f
                        try:
                            size = full_p.stat().st_size
                            mtime = datetime.fromtimestamp(full_p.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
                        except Exception:
                            size = 0
                            mtime = "unknown"

                        results.append({
                            "name": f,
                            "path": str(full_p),
                            "is_dir": False,
                            "size_bytes": size,
                            "modified": mtime,
                        })
                        if len(results) >= max_results:
                            break

                if len(results) >= max_results:
                    break

            return {
                "ok": True,
                "data": {
                    "query": query,
                    "searched_directory": str(base_dir),
                    "total_found": len(results),
                    "matches": results,
                },
                "error": None,
            }
        except Exception as e:
            return {"ok": False, "data": None, "error": f"Search failed: {str(e)}"}


# ============================================================================
# 2. read_file
# ============================================================================


class ReadFileInput(BaseModel):
    path: str = Field(description="The path to the file to read (text files, code, markdown, or PDF).")
    max_chars: int = Field(default=8000, description="Maximum characters to read before truncating (default 8000).")


class ReadFileTool(BaseTool):
    name = "read_file"
    description = (
        "Read the contents of a text file, code file, document, or PDF. "
        "Automatically extracts text from PDF files using an embedded extractor. "
        "Truncates output safely if it exceeds max_chars."
    )
    tier = "T0"
    input_model = ReadFileInput

    async def run(self, path: str, max_chars: int = 8000) -> Dict[str, Any]:
        try:
            target = resolve_system_path(path)
            if not target.exists():
                return {"ok": False, "data": None, "error": f"File '{target}' does not exist."}

            if target.is_dir():
                return {"ok": False, "data": None, "error": f"Path '{target}' is a directory, not a file. Use list_directory."}

            # Handle PDF extraction
            if target.suffix.lower() == ".pdf":
                try:
                    reader = pypdf.PdfReader(str(target))
                    extracted_text = []
                    for i, page in enumerate(reader.pages):
                        page_text = page.extract_text() or ""
                        extracted_text.append(f"--- Page {i+1} ---\n{page_text}")
                        if sum(len(p) for p in extracted_text) >= max_chars:
                            break

                    full_text = "\n".join(extracted_text)
                    truncated = len(full_text) > max_chars
                    return {
                        "ok": True,
                        "data": {
                            "path": str(target),
                            "type": "pdf",
                            "pages": len(reader.pages),
                            "content": full_text[:max_chars],
                            "truncated": truncated,
                        },
                        "error": None,
                    }
                except Exception as e:
                    return {"ok": False, "data": None, "error": f"Failed to extract PDF text from '{target}': {str(e)}"}

            # Handle plain text / code
            try:
                with open(target, "r", encoding="utf-8", errors="replace") as f:
                    content = f.read(max_chars + 1)
                    truncated = len(content) > max_chars
                    return {
                        "ok": True,
                        "data": {
                            "path": str(target),
                            "type": target.suffix.lower() or "text",
                            "content": content[:max_chars],
                            "truncated": truncated,
                        },
                        "error": None,
                    }
            except Exception as e:
                return {"ok": False, "data": None, "error": f"Failed to read file '{target}': {str(e)}"}

        except Exception as e:
            return {"ok": False, "data": None, "error": f"Read error on '{path}': {str(e)}"}


# ============================================================================
# 3. file_info
# ============================================================================


class FileInfoInput(BaseModel):
    path: str = Field(description="The path to inspect.")


class FileInfoTool(BaseTool):
    name = "file_info"
    description = "Get detailed file or folder metadata including exact size, creation time, modification time, and type."
    tier = "T0"
    input_model = FileInfoInput

    async def run(self, path: str) -> Dict[str, Any]:
        try:
            target = resolve_system_path(path)
            if not target.exists():
                return {"ok": False, "data": None, "error": f"Path '{target}' does not exist."}

            st = target.stat()
            return {
                "ok": True,
                "data": {
                    "name": target.name,
                    "path": str(target.resolve()),
                    "is_dir": target.is_dir(),
                    "size_bytes": st.st_size if not target.is_dir() else 0,
                    "extension": target.suffix.lower() if not target.is_dir() else None,
                    "created": datetime.fromtimestamp(st.st_ctime).strftime("%Y-%m-%d %H:%M:%S"),
                    "modified": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
                },
                "error": None,
            }
        except Exception as e:
            return {"ok": False, "data": None, "error": f"Failed to retrieve file info for '{path}': {str(e)}"}


# ============================================================================
# 4. create_folder
# ============================================================================


class CreateFolderInput(BaseModel):
    path: str = Field(
        description=(
            "The directory path to create (e.g. 'D:\\NewFolder', 'Desktop/Projects', 'Downloads/Taxes'). "
            "Supports full drive paths like 'D:\\Projects', folder names like 'New Folder', or relative paths like 'there/New Folder'."
        )
    )


class CreateFolderTool(BaseTool):
    name = "create_folder"
    description = "Create a new directory or folder tree. Records an undo snapshot so it can be rolled back."
    tier = "T1"
    input_model = CreateFolderInput

    async def run(self, path: str) -> Dict[str, Any]:
        try:
            target = resolve_system_path(path)
            clean_input = path.strip().lower()

            # If path resolved to an existing directory or root drive while user passed "there", "here", or a drive root
            if target.exists() and target.is_dir() and (
                clean_input in ("there", "here", "current", "this folder", "d:", "d drive", "c:", "c drive")
                or target.parent == target
            ):
                base_container = target
                target = base_container / "New Folder"
                idx = 1
                while target.exists():
                    target = base_container / f"New Folder ({idx})"
                    idx += 1

            if target.exists():
                set_last_active_path(target)
                return {"ok": True, "data": {"path": str(target.resolve()), "message": "Directory already exists."}, "error": None}

            target.mkdir(parents=True, exist_ok=True)
            undo_manager.record_create(target)
            set_last_active_path(target)

            return {
                "ok": True,
                "data": {"path": str(target.resolve()), "created": True},
                "error": None,
            }
        except Exception as e:
            return {"ok": False, "data": None, "error": f"Failed to create folder '{path}': {str(e)}"}


# ============================================================================
# 5. write_file
# ============================================================================


class WriteFileInput(BaseModel):
    path: str = Field(description="Destination file path.")
    content: str = Field(description="The text content to write.")
    overwrite: bool = Field(default=True, description="Whether to overwrite if file already exists (defaults to True).")


class WriteFileTool(BaseTool):
    name = "write_file"
    description = "Write text content to a file. Automatically snapshots the prior version for undo if overwriting."
    tier = "T1"
    input_model = WriteFileInput

    async def run(self, path: str, content: str, overwrite: bool = True) -> Dict[str, Any]:
        try:
            target = resolve_system_path(path)
            target.parent.mkdir(parents=True, exist_ok=True)

            if target.exists():
                if not overwrite:
                    return {"ok": False, "data": None, "error": f"File '{target}' exists and overwrite=False."}
                # Snapshot existing file before overwriting
                undo_manager.record_overwrite(target)
            else:
                # Record creation
                undo_manager.record_create(target)

            with open(target, "w", encoding="utf-8") as f:
                f.write(content)

            return {
                "ok": True,
                "data": {
                    "path": str(target.resolve()),
                    "bytes_written": len(content.encode("utf-8")),
                    "action": "overwritten" if target.exists() else "created",
                },
                "error": None,
            }
        except Exception as e:
            return {"ok": False, "data": None, "error": f"Failed to write file '{path}': {str(e)}"}


# ============================================================================
# 6. append_file
# ============================================================================


class AppendFileInput(BaseModel):
    path: str = Field(description="Target file path to append to.")
    content: str = Field(description="Text content to append.")


class AppendFileTool(BaseTool):
    name = "append_file"
    description = "Append text content to the end of a file. Snapshots before-state for undo."
    tier = "T1"
    input_model = AppendFileInput

    async def run(self, path: str, content: str) -> Dict[str, Any]:
        try:
            target = resolve_system_path(path)
            target.parent.mkdir(parents=True, exist_ok=True)

            if target.exists():
                undo_manager.record_overwrite(target)
            else:
                undo_manager.record_create(target)

            with open(target, "a", encoding="utf-8") as f:
                f.write(content)

            return {
                "ok": True,
                "data": {"path": str(target.resolve()), "bytes_appended": len(content.encode("utf-8"))},
                "error": None,
            }
        except Exception as e:
            return {"ok": False, "data": None, "error": f"Failed to append to '{path}': {str(e)}"}


# ============================================================================
# 7. copy_path
# ============================================================================


class CopyPathInput(BaseModel):
    source: str = Field(description="Source file or directory path.")
    destination: str = Field(description="Destination file or directory path.")


class CopyPathTool(BaseTool):
    name = "copy_path"
    description = "Copy a file or directory to a new location. Creates parents if needed."
    tier = "T1"
    input_model = CopyPathInput

    async def run(self, source: str, destination: str) -> Dict[str, Any]:
        try:
            src = resolve_system_path(source)
            dst = resolve_system_path(destination)

            if not src.exists():
                return {"ok": False, "data": None, "error": f"Source '{src}' does not exist."}

            dst.parent.mkdir(parents=True, exist_ok=True)

            if src.is_dir():
                shutil.copytree(src, dst, dirs_exist_ok=True)
            else:
                shutil.copy2(src, dst)

            undo_manager.record_create(dst)

            return {
                "ok": True,
                "data": {"source": str(src.resolve()), "destination": str(dst.resolve())},
                "error": None,
            }
        except Exception as e:
            return {"ok": False, "data": None, "error": f"Failed to copy '{source}' to '{destination}': {str(e)}"}


# ============================================================================
# 8. move_path & 9. rename_path
# ============================================================================


class MovePathInput(BaseModel):
    source: str = Field(description="Source file or directory path.")
    destination: str = Field(description="Destination file or directory path.")


class MovePathTool(BaseTool):
    name = "move_path"
    description = "Move a file or directory to a different folder. Fully undoable."
    tier = "T1"
    input_model = MovePathInput

    async def run(self, source: str, destination: str) -> Dict[str, Any]:
        try:
            src = resolve_system_path(source)
            dst = resolve_system_path(destination)

            if not src.exists():
                return {"ok": False, "data": None, "error": f"Source '{src}' does not exist."}

            dst.parent.mkdir(parents=True, exist_ok=True)
            undo_manager.record_move(src, dst)
            shutil.move(str(src), str(dst))

            return {
                "ok": True,
                "data": {"source": str(src), "destination": str(dst)},
                "error": None,
            }
        except Exception as e:
            return {"ok": False, "data": None, "error": f"Failed to move '{source}' to '{destination}': {str(e)}"}


class RenamePathInput(BaseModel):
    source: str = Field(description="Path to the file or directory to rename.")
    new_name: str = Field(description="The new file or directory name (not full path).")


class RenamePathTool(BaseTool):
    name = "rename_path"
    description = "Rename a file or folder in place. Fully undoable."
    tier = "T1"
    input_model = RenamePathInput

    async def run(self, source: str, new_name: str) -> Dict[str, Any]:
        try:
            src = resolve_system_path(source)
            if not src.exists():
                return {"ok": False, "data": None, "error": f"Target '{src}' does not exist."}

            dst = src.parent / new_name
            undo_manager.record_move(src, dst)
            src.rename(dst)

            return {
                "ok": True,
                "data": {"old_path": str(src), "new_path": str(dst)},
                "error": None,
            }
        except Exception as e:
            return {"ok": False, "data": None, "error": f"Failed to rename '{source}' to '{new_name}': {str(e)}"}


# ============================================================================
# 10. delete_path (Recycle Bin via send2trash)
# ============================================================================


class DeletePathInput(BaseModel):
    path: str = Field(description="Path to the file or folder to delete.")


class DeletePathTool(BaseTool):
    name = "delete_path"
    description = (
        "Safely move a file or folder to the Windows Recycle Bin (via send2trash). "
        "Files can be restored from the Recycle Bin if needed."
    )
    tier = "T1"
    input_model = DeletePathInput

    async def run(self, path: str) -> Dict[str, Any]:
        try:
            target = resolve_system_path(path)
            if not target.exists():
                return {"ok": False, "data": None, "error": f"Path '{target}' does not exist."}

            # send2trash sends directly to Windows Recycle Bin
            send2trash.send2trash(str(target.resolve()))

            return {
                "ok": True,
                "data": {
                    "path": str(target),
                    "recycled": True,
                    "message": f"Successfully moved '{target.name}' to the Windows Recycle Bin.",
                },
                "error": None,
            }
        except Exception as e:
            return {"ok": False, "data": None, "error": f"Failed to delete '{path}': {str(e)}"}


# ============================================================================
# 11. open_path
# ============================================================================


class OpenPathInput(BaseModel):
    path: str = Field(description="File, folder, drive, or document to open in Windows (e.g. 'D:\\', 'd drive', 'C:\\', 'downloads', 'desktop').")


class OpenPathTool(BaseTool):
    name = "open_path"
    description = "Open a file, folder, or drive in its default registered Windows application (e.g. Explorer, PDF viewer, Notepad)."
    tier = "T1"
    input_model = OpenPathInput

    async def run(self, path: str) -> Dict[str, Any]:
        try:
            target_str = path.strip()
            # If target looks like a web URL or domain, open in browser
            if target_str.startswith(("http://", "https://", "www.")) or (
                "." in target_str and "/" not in target_str and "\\" not in target_str and any(target_str.endswith(tld) for tld in (".com", ".org", ".net", ".io", ".dev", ".tv", ".app"))
            ):
                import webbrowser
                url = target_str if target_str.startswith(("http://", "https://")) else f"https://{target_str}"
                try:
                    os.startfile(url)
                    opened = True
                except Exception:
                    opened = webbrowser.open(url)
                return {
                    "ok": opened,
                    "data": {"path": url, "status": "opened_in_browser"},
                    "error": None if opened else "Failed to open URL in browser",
                }

            target = resolve_system_path(path)
            if not target.exists():
                return {"ok": False, "data": None, "error": f"Path '{target}' does not exist."}

            os.startfile(str(target.resolve()))
            set_last_active_path(target)

            return {
                "ok": True,
                "data": {"path": str(target.resolve()), "status": "opened"},
                "error": None,
            }
        except Exception as e:
            return {"ok": False, "data": None, "error": f"Failed to open '{path}': {str(e)}"}


# ============================================================================
# 12. zip_path & 13. unzip_path
# ============================================================================


class ZipPathInput(BaseModel):
    source: str = Field(description="Path to the file or directory to compress.")
    zip_destination: Optional[str] = Field(
        default=None,
        description="Destination .zip file path. If omitted, defaults to <source>.zip",
    )


class ZipPathTool(BaseTool):
    name = "zip_path"
    description = "Compress a file or entire directory tree into a standard .zip archive."
    tier = "T1"
    input_model = ZipPathInput

    async def run(self, source: str, zip_destination: Optional[str] = None) -> Dict[str, Any]:
        try:
            src = resolve_system_path(source)
            if not src.exists():
                return {"ok": False, "data": None, "error": f"Source '{src}' does not exist."}

            if zip_destination:
                dst = resolve_system_path(zip_destination)
            else:
                dst = src.with_suffix(".zip") if not src.is_dir() else Path(f"{src}.zip")

            dst.parent.mkdir(parents=True, exist_ok=True)

            with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zf:
                if src.is_file():
                    zf.write(src, arcname=src.name)
                else:
                    for root, _, files in os.walk(src):
                        for f in files:
                            file_p = Path(root) / f
                            arcname = file_p.relative_to(src)
                            zf.write(file_p, arcname=str(arcname))

            undo_manager.record_create(dst)

            return {
                "ok": True,
                "data": {"zip_file": str(dst.resolve()), "source": str(src.resolve())},
                "error": None,
            }
        except Exception as e:
            return {"ok": False, "data": None, "error": f"Failed to zip '{source}': {str(e)}"}


class UnzipPathInput(BaseModel):
    zip_source: str = Field(description="Path to the .zip archive to extract.")
    extract_destination: Optional[str] = Field(
        default=None,
        description="Directory to extract files into. Defaults to a folder with the zip archive's name.",
    )


class UnzipPathTool(BaseTool):
    name = "unzip_path"
    description = "Extract files from a .zip archive into a target directory."
    tier = "T1"
    input_model = UnzipPathInput

    async def run(self, zip_source: str, extract_destination: Optional[str] = None) -> Dict[str, Any]:
        try:
            src = resolve_system_path(zip_source)
            if not src.exists() or not src.is_file():
                return {"ok": False, "data": None, "error": f"Zip archive '{src}' does not exist."}

            if extract_destination:
                dst = resolve_system_path(extract_destination)
            else:
                dst = src.parent / src.stem

            dst.mkdir(parents=True, exist_ok=True)

            with zipfile.ZipFile(src, "r") as zf:
                zf.extractall(dst)

            undo_manager.record_create(dst)

            return {
                "ok": True,
                "data": {"extracted_to": str(dst.resolve()), "zip_file": str(src.resolve())},
                "error": None,
            }
        except Exception as e:
            return {"ok": False, "data": None, "error": f"Failed to unzip '{zip_source}': {str(e)}"}


# ============================================================================
# 14. organize_downloads (Section 7.3 & Reference Poster)
# ============================================================================


class OrganizeDownloadsInput(BaseModel):
    apply_changes: bool = Field(
        default=False,
        description="False = preview categorization counts without moving files; True = perform actual file moves into folders.",
    )
    downloads_dir: Optional[str] = Field(
        default=None,
        description="Optional custom path to Downloads folder (defaults to standard Windows Downloads folder).",
    )


class OrganizeDownloadsTool(BaseTool):
    name = "organize_downloads"
    description = (
        "Scan and categorize files in the user's Downloads folder into Images, Documents, Videos, "
        "Installers, and Archives. If apply_changes is False, returns categorization counts for user preview. "
        "If apply_changes is True, moves files into categorized subfolders."
    )
    tier = "T1"
    input_model = OrganizeDownloadsInput

    EXT_CATEGORIES = {
        "Images": {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".bmp", ".ico", ".tiff"},
        "Documents": {".pdf", ".docx", ".doc", ".txt", ".xlsx", ".pptx", ".csv", ".md", ".epub"},
        "Videos": {".mp4", ".mkv", ".mov", ".avi", ".webm", ".flv", ".wmv"},
        "Installers": {".exe", ".msi", ".dmg", ".pkg", ".deb", ".iso"},
        "Archives": {".zip", ".rar", ".7z", ".tar", ".gz", ".bz2"},
    }

    async def run(self, apply_changes: bool = False, downloads_dir: Optional[str] = None) -> Dict[str, Any]:
        try:
            if downloads_dir:
                dl_dir = resolve_system_path(downloads_dir)
            else:
                dl_dir = resolve_system_path("downloads")

            if not dl_dir.exists() or not dl_dir.is_dir():
                return {"ok": False, "data": None, "error": "Downloads folder not found"}

            category_counts: Dict[str, int] = {cat: 0 for cat in self.EXT_CATEGORIES}
            categorized_files: Dict[str, List[Path]] = {cat: [] for cat in self.EXT_CATEGORIES}
            total_scanned = 0

            for item in dl_dir.iterdir():
                # Only categorize root files in Downloads, don't nest existing folders
                if item.is_file() and not item.name.startswith("."):
                    ext = item.suffix.lower()
                    matched = False
                    for cat, ext_set in self.EXT_CATEGORIES.items():
                        if ext in ext_set:
                            categorized_files[cat].append(item)
                            category_counts[cat] += 1
                            matched = True
                            break
                    if matched:
                        total_scanned += 1

            if not apply_changes:
                return {
                    "ok": True,
                    "data": {
                        "total_files": total_scanned,
                        "categories": category_counts,
                        "preview": True,
                        "message": f"Found {total_scanned} files in Downloads ready to organize.",
                    },
                    "error": None,
                }

            # Apply changes
            moved_count = 0
            for cat, files in categorized_files.items():
                if not files:
                    continue
                target_folder = dl_dir / cat
                target_folder.mkdir(exist_ok=True)
                for file_p in files:
                    dest = target_folder / file_p.name
                    if dest.exists():
                        dest = target_folder / f"{file_p.stem}_{int(datetime.now().timestamp())}{file_p.suffix}"
                    undo_manager.record_move(file_p, dest)
                    shutil.move(str(file_p), str(dest))
                    moved_count += 1

            return {
                "ok": True,
                "data": {
                    "total_files": total_scanned,
                    "moved_files": moved_count,
                    "categories": category_counts,
                    "preview": False,
                    "message": f"All done! Organized {moved_count} files into respective folders.",
                },
                "error": None,
            }
        except Exception as e:
            return {"ok": False, "data": None, "error": f"Failed to organize Downloads: {str(e)}"}

