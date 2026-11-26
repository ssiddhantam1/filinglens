# Every record carries a user id before there is authentication

A `user_id` column exists from the first migration, filled with a fixed default user until authentication arrives. Retrieval owns user isolation, so callers pass a user and cannot forget the filter. The Provider usage table is the one exception, because a Budget belongs to the whole installation. Adding the column later would mean migrating every table and re-indexing every chunk.
