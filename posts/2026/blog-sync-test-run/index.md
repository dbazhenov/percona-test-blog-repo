---
title: "Test run: publishing a post through the blog repository"
id: blog-sync-test-run
date: "2026-12-15T09:00:00-08:00"
draft: false
origin: percona
description: "A short test post that checks the full path: a pull request from a fork, the preview, the merge, and the import into WordPress."
authors:
  - filip-hanaczewski
categories:
  - Open Source
tags:
  - GitHub
  - example
images:
  - cover.png
---

This is a test post. It checks that a post opened as a pull request from a fork goes all the way to the blog: the check, the preview link, the merge, and the import into WordPress.

## What this run checks

1. The Feed check passes on the pull request.
2. The preview comment links to a working preview.
3. After the merge, the Feed publish job sends the post to WordPress.
4. The post appears on the prototype blog with the publication date set at merge time.

## A code block

```bash
make -C tools check
```

If you can read this on the prototype blog, the path works end to end.
