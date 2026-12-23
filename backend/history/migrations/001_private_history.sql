create table profiles (owner text primary key);
create table lesions (
    owner text not null references profiles(owner), lesion_id text not null,
    primary key(owner, lesion_id)
);
create table screenings (
    id text primary key, owner text not null, lesion_id text not null,
    created text not null, context text not null, version text not null,
    status text not null check(status in ('queued','processing','completed','failed')),
    result text, capabilities text not null default '{}',
    foreign key(owner,lesion_id) references lesions(owner,lesion_id)
);
create index history_order on screenings(owner, created desc, id desc);
create index lesion_order on screenings(owner, lesion_id, created desc, id desc);
create table consents (
    screening text primary key references screenings(id) on delete cascade,
    retain_images integer not null check(retain_images in (0,1)), recorded_at text not null
);
-- Private transactional bucket. No web server or client has a path to these objects.
create table assets (
    screening text not null references screenings(id) on delete cascade,
    kind text not null check(kind in ('image','gradcam_heatmap','quality_overlay','segmentation_mask')),
    media text not null, metadata text not null, content blob not null,
    primary key(screening,kind)
);
create trigger enforce_consent before insert on assets
when coalesce((select retain_images from consents where screening=new.screening),0) != 1
begin select raise(abort,'Consent required'); end;
create table events (
    screening text not null references screenings(id) on delete cascade,
    sequence integer not null, payload text not null, primary key(screening,sequence)
);
pragma user_version=1;
