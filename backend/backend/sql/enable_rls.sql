DO $$
DECLARE r record;
BEGIN
  FOR r IN SELECT tablename FROM pg_tables WHERE schemaname = 'public' LOOP
    EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', r.tablename);
  END LOOP;
END $$;
ALTER TABLE public.forum_tag ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.forum_post ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.forum_post_tags ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.forum_comment ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.forum_vote ENABLE ROW LEVEL SECURITY;