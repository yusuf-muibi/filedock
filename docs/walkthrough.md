# Walkthrough

Read this next to the code. Each part ends with a question worth being able to answer.

## 1. A request arrives: `app/main.py`

`limit_body` looks at the `Content-Length` header and refuses a body that is too large before reading it. A body sent without a length is refused as well.

*Why check the header when the upload code checks the size again?*

## 2. Who is asking: `app/security.py`

Passwords are hashed with Argon2, which is slow on purpose. Logging in creates a random token. Redis stores a SHA 256 hash of the token with an expiry time, and logging out deletes it.

When an email is unknown, the password is still checked against a dummy hash. Without that, unknown emails would answer faster and reveal who has an account.

*Why is a fast hash fine for tokens but not for passwords?*

## 3. Uploading: `upload` in `app/items.py`

1. Clean the name and check the size.
2. Work out the type from the bytes.
3. Lock the owner's row, then add up the storage they use.
4. Save the bytes, then commit the row. If the commit fails, the bytes are removed.
5. Queue the previews, but only after the commit. A worker that started sooner might not find the row.

*What could go wrong with two uploads at once if step 3 had no lock?*

## 4. Folders: `app/models.py`

Files and folders share one table, and `parent_id` points to the folder above. The database enforces the rules that matter most: no two items with one name in a folder, and no deleting a folder that has items.

Normally PostgreSQL treats every null as different, so the top level could hold two files with one name. `NULLS NOT DISTINCT` closes that gap.

*Why does moving a folder need to walk up through its new parents?*

## 5. Previews: `app/thumbnails.py`

The worker opens the image, checks how many pixels it has, turns it the right way up and saves three sizes. The pixel check comes first because a very small file can unpack into an image large enough to fill the memory.

A file can be deleted while its job runs. The job then finds no row to update and cleans up after itself.

*Why make previews in a worker instead of during the upload?*

## 6. Downloading: `download` in `app/items.py`

A public file opens for anyone. A private one opens only for its owner, and everyone else gets the same 404 as for a file that doesn't exist. Only images open inside the browser. Everything else downloads, so an uploaded file can't run as a web page.

*Why is 404 better here than 403?*
