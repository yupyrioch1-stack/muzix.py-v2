-- Supabase SQL Editor ထဲမှာ ဒီ code ကို run ပါ

create table if not exists tracks (
  id              bigserial primary key,
  title           text        not null,
  url             text        not null,
  video_id        text        not null unique,
  duration        integer     default 0,
  thumbnail       text,
  uploader        text,
  chat_id         text,
  requested_by    text,
  requested_by_id text,
  telegram_file_id text,
  file_size       bigint      default 0,
  created_at      timestamptz default now()
);

-- Search အတွက် index
create index if not exists tracks_title_idx on tracks using gin(to_tsvector('english', title));
create index if not exists tracks_created_at_idx on tracks (created_at desc);
create index if not exists tracks_video_id_idx on tracks (video_id);

-- RLS disable (bot only access)
alter table tracks disable row level security;
