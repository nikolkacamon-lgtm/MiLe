# Security Policy

## Supported Versions

Only the latest release line receives security fixes.

| Version | Supported          |
| ------- | ------------------ |
| 1.1.x   | :white_check_mark: |
| < 1.1   | :x:                |

## Reporting a Vulnerability

Please **do not open a public issue** for security problems.

Report them privately through GitHub: open the **Security** tab of this repository, choose **Report a vulnerability**, and describe the problem. If that option is not available, open a regular issue that says only that you have a security report (without details) and I will arrange a private channel.

Please include:

- what you found and why it is a security problem;
- steps to reproduce it (MiLe version, operating system, Python version);
- the impact you expect, if you can tell.

What to expect:

- I will acknowledge your report within about 7 days (MiLe is maintained by one person, so this is best effort).
- I will confirm whether the report is accepted or declined, and keep you updated while a fix is prepared.
- Accepted issues are fixed in a new release and mentioned in `CHANGELOG.md`; you will be credited unless you prefer not to be.

## Scope

In scope: problems in MiLe's own code, for example unsafe handling of file names, paths or playlist data, or unsafe use of external commands (`yt-dlp`, `ffmpeg`, `chafa`).

Out of scope: vulnerabilities in third-party tools and libraries that MiLe uses (mpv/libmpv, yt-dlp, ffmpeg, Textual and others). Please report those to their own projects.
