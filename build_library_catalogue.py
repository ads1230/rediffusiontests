"""Writes catalogue/ : a static stand-in for the Media Catalogue, so the review library shows
its own posters, banners, title logos and descriptions in reDiffusion.

    python3 build_library_catalogue.py            (run in this folder after catalogue.json or art/ changes)

Point the app at it with its catalogue address (defaults key mediaCatalogueBaseURL):
    https://ads1230.github.io/rediffusiontests/catalogue        (iPhone, iPad, Mac)
    https://ads1230.github.io/rediffusiontests/catalogue-tv     (Apple TV: lettered posters)
Series descriptions come from library_descriptions.json; film descriptions from catalogue.json.
Lettered posters get a plain cut from the wide still (plain_posters.swift + poster_crops.json),
because the app prints the title on its cards itself."""
import json,os,re,sys
here=os.path.dirname(os.path.abspath(__file__))
ART_URL="https://ads1230.github.io/rediffusiontests/art/"
def load(src): return json.load(open(os.path.join(src,'catalogue.json'),encoding='utf-8'))
def numbered(show):
    """(season, episode, entry) for every episode; specials without numbers follow the last season."""
    out=[]; last=0; extra=0
    for e in show.get('episodes',[]):
        if 'season' in e: last=max(last,e['season']); out.append((e['season'],e['episode'],e))
    for e in show.get('episodes',[]):
        if 'season' not in e: extra+=1; out.append((last+1,extra,e))
    return out
def short(t):
    s=re.split(r'(?<=[.!?])\s+',t.strip()); o=s[0]
    if len(s)>1 and len(o)+len(s[1])<150: o+=' '+s[1]
    return o
def dump(path,obj):
    os.makedirs(os.path.dirname(path),exist_ok=True)
    json.dump(obj,open(path,'w',encoding='utf-8'),ensure_ascii=False)
def catalogue(src,out,art,lettered=False):
    prem=json.load(open(os.path.join(here,'library_descriptions.json'),encoding='utf-8'))
    results=[]; films=shows=0
    for i,x in enumerate(load(src)):
        mid=990001+i; eps=numbered(x)
        desc=x.get('summary') or prem[x['id'].split('-')[0]]
        # lettered posters have a plain cut (art/posters-plain): the app prints the title on cards itself
        plain=os.path.exists(os.path.join(src,'art','posters-plain',x['id']+'.jpg'))
        poster=f"{art}{'posters-plain' if plain and not lettered else 'posters'}/{x['id']}.jpg"; still=f"{art}stills/{x['id']}.jpg"
        body={'id':mid,'poster':poster,'backdrop':still,'logo':f"{art}logos/{x['id']}.png",'runtime':x['minutes'],
              'description':desc,'description_short':short(desc),'description_source':'review',
              'genres':[c for c in x['categories'] if c!='Film'][:3]}
        if eps:
            shows+=1
            results.append({'id':mid,'media_type':'tv','title':x['title'],'poster':poster})
            # a folder index, so the season lists can sit underneath the show's own address
            dump(f"{out}/api/tv/{mid}/index.html",{'show':dict(body,name=x['title'])})
            for season in sorted({s for s,_,_ in eps}):
                dump(f"{out}/api/tv/{mid}/seasons/{season}",{'episodes':[
                    {'season_number':s,'episode_number':n,'title':e['title'],'description':e['summary'],
                     'description_short':short(e['summary']),'description_source':'review',
                     'runtime':e.get('minutes',x['minutes']),'thumbnail':still} for s,n,e in eps if s==season]})
        else:
            films+=1
            results.append({'id':mid,'media_type':'movie','title':x['title'],'poster':poster})
            dump(f"{out}/api/movies/{mid}",{'movie':dict(body,title=x['title'])})
    dump(out+'/api/search',{'results':results})
    dump(out+'/health',{'success':True})
    dump(out+'/api/health',{'success':True,'hydration':{'movies':{'complete':films},'tv_shows':{'complete':shows}}})
    print(films,'films',shows,'series')
if __name__=='__main__':
    art=sys.argv[1] if len(sys.argv)>1 else ART_URL
    catalogue(here,os.path.join(here,'catalogue'),art)
    # Apple TV cards carry no name: its copy keeps the lettered posters
    catalogue(here,os.path.join(here,'catalogue-tv'),art,lettered=True)
