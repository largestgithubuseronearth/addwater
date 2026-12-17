# online.py
#
# Copyright 2025 Qwery
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.
#
# SPDX-License-Identifier: GPL-3.0-or-later


import logging
import os
import tarfile
from enum import Enum
from os.path import exists
from pathlib import Path
from typing import ClassVar

import requests
from addwater import info
from addwater.model.paths import aw_tmp_dir, ensure_exists
from packaging.version import Version

log = logging.getLogger("online_manager")


# TODO make this handle requests asynchronously and use callbacks to report the status
# This would allow the app to launch instantly, even if internet speed is poor

class OnlineStatus(Enum):
    NO_UPDATE = 0
    UPDATED = 1
    DISCONNECTED = 2
    RATELIMITED = 3
    OTHER_ERROR = 1024


# Rename to "SimpleGithubDownloader" or something
class OnlineManager:
    """A simple Github release downloader.
    :theme_url: URL to the theme's Github repo"""

    # TODO should update API usage here if possible
    headers: ClassVar = {"X-Github-Api-Version": "2022-11-28",
                         "User-Agent": (info.APP_ID + "/" + info.VERSION)}

    update_version: Version
    theme_url: str

    def __init__(self, theme_url: str) -> None:
        self.theme_url = theme_url

    def update_theme(self, installed_version: Version, dest: Path) -> OnlineStatus:
        """Check for versions greater than [installed_version] and if available,
        downloads and extracts it to the [dest] path.

        :installed_version: Current theme version to compare releases to.
        :dest: Path to place extracted theme files in"""
        log.info("checking for updates...")
        self.update_version = installed_version

        # Check for a new update
        try:
            update_info = self.get_release_info(self.theme_url)
        except NetworkException:
            return OnlineStatus.DISCONNECTED

        calls_left = update_info["ratelimit_remaining"]
        if ratelimit_exceeded(calls_left):
            log.warning("approaching Github rate limit")
            return OnlineStatus.RATELIMITED

        if not (update_info["version"] > installed_version) and destination_exists(dest):
            log.info("no update available")
            return OnlineStatus.NO_UPDATE

        # Download and extract theme release
        ensure_exists(dest)
        log.info("update available. getting it now...")
        self.update_version = update_info["version"]

        try:
            tarball = self.download_tarball(update_info["tarball_url"])
        except requests.ConnectionError:
            log.exception("connection error:")
            return OnlineStatus.DISCONNECTED
        except requests.RequestException:
            log.exception()
            return OnlineStatus.OTHER_ERROR

        try:
            extract_tarball(tarball, dest)
        except (FileNotFoundError, tarfile.TarError):
            log.exception("release tarball couldn't be extracted:")
            return OnlineStatus.OTHER_ERROR

        return OnlineStatus.UPDATED

    def get_update_version(self) -> Version:
        return self.update_version

    def get_release_info(self, gh_url: str) -> dict[Version, int, str]:
        """Check if a new release of the theme is available

        :gh_url: fully-qualified url to a github api releases endpoint
        Returns: dict("version", Version; "ratelimit_remaining", int; "tarball_url", str)
        """
        HEADERS = self.headers + {"Accept": "application/vnd.github+json"}

        try:
            response = requests.get(gh_url, headers=HEADERS, timeout=10)
        except requests.RequestException:
            log.exception("failed to get release info:")
            raise NetworkException("failed to connect to Github")

        api_calls_left = int(response.headers["x-ratelimit-remaining"])
        try:
            latest_release = response.json()[0]
            version = Version(latest_release["tag_name"])
            tarball_url = latest_release["tarball_url"]
        except requests.JSONDecodeError:
            log.exception("failed to decode JSON:")
            version = None
            tarball_url = None

        release_info = {
            "version": version,
            "ratelimit_remaining": api_calls_left,
            "tarball_url": tarball_url,
        }
        return release_info

    def download_tarball(self, tarball_url: str) -> None:
        HEADERS = self.headers + {"Accept": "application/vnd.github.x-gzip+json"}
        TARBALL = aw_tmp_dir() / "download.tar.gz"

        response = requests.get(tarball_url, headers=HEADERS, timeout=10)
        with open(file=TARBALL, mode="wb") as file:
            file.write(response.content)
        log.debug("Successfully downloaded release from Github")

        return TARBALL

def destination_exists(dest: Path) -> bool:
    """Ensure the directory exists and isn't empty"""
    return exists(dest) and dest.is_dir(follow_symlinks=False) and (len(os.listdir(dest)) > 0)

def ratelimit_exceeded(api_calls_left: int) -> bool:
    CHOSEN_LIMIT = 10
    log.debug(f"Remaining Github API calls for the next hour: {api_calls_left}")
    return bool(api_calls_left < CHOSEN_LIMIT)

def update_available(new: Version, current: Version) -> bool:
    return new > current

def extract_tarball(tarball: Path, dest: Path) -> None:
    if not exists(tarball):
        return FileNotFoundError(f"tarball doesn't exist: {tarball}")

    with tarfile.open(tarball) as tf:
        folder = next(m.name for m in tf.members if m.name.startswith("rafaelmardojai-firefox-gnome-theme-"))
        tf.extractall(path=(aw_tmp_dir() / "extracted"), filter="data")

    out = aw_tmp_dir() / "extracted" / folder
    out = out.replace(dest)

    log.debug(f"Successfully unzipped the file to {out}")

    return out



class NetworkException(Exception):
    pass


class OnlineManagerError(Exception):
    pass

class ExtractionException(Exception):
    pass
