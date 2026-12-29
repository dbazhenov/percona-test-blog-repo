---
title: "Test: publishing through the WordPress REST API"
id: api-flow-test
date: "2026-12-29T10:00:00-08:00"
draft: false
origin: percona
description: "A test post that goes through the whole flow: pull request, check, preview, merge, and publishing through the WordPress REST API."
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

This post tests the full path from a pull request to WordPress, without the sync plugin.

## The flow

![The steps this post goes through](flow.png)

1. A pull request with this file.
2. The Feed check builds and validates the post.
3. A preview link appears on the pull request.
4. After the merge, GitHub Actions sends the post to WordPress through the REST API.

## A code block

```bash
make -C tools check
```

If this post shows up in WordPress as a draft, the path works.
