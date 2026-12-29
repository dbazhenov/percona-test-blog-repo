---
title: "Test: a post by a new community author"
id: new-community-author-test
date: "2026-12-29T09:00:00-08:00"
draft: false
origin: community
description: "A test post by a fictional community author who has no profile yet."
authors:
  - nora-community
categories:
  - PostgreSQL
  - AI & Vector
tags:
  - AI
  - Community
  - not-a-real-tag
images:
  - cover.png
---

This is a test post by a fictional community author.

![The steps this post goes through](flow.png)

## What to check

1. A new profile exists for the author, with the name, bio and photo from git.
2. The author type of the post is Community.
3. Both categories are set, including AI & Vector.
4. The tags are AI and Community. The third tag, `not-a-real-tag`, is left out and is not created.
5. The cover is the featured image, not the picture in the text.
6. The publication date is the day the post was published.
