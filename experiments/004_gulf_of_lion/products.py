"""Reproducible G3 maps, report, evidence, and explicit sealing gate."""
from datetime import datetime, timezone
import csv, hashlib, json, math, platform, sys
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import ListedColormap
import numpy as np

BOUNDS=(2.,6.,41.5,44.5)
KEY_LEVELS=(0,-60,-90,-120)
FIGURES=("control.png","comparativa.png","plataforma_120m.png","perfiles.png","superficie.png")
CSV_FILES=("levels.csv","components.csv","transects.csv","profiles.csv","sensitivity.csv")
PROFILE_IDS=("roussillon_east_center","roussillon_east_offset_minus","roussillon_east_offset_plus",
    "languedoc_sse_center","languedoc_sse_offset_minus","languedoc_sse_offset_plus",
    "camargue_south_center","camargue_south_offset_minus","camargue_south_offset_plus")
PLATFORM_LABELS={"roussillon_east_center":("Rosellón",(2.45,42.95)),
    "languedoc_sse_center":("Languedoc",(3.25,43.8)),
    "camargue_south_center":("Camarga",(4.65,43.98))}

def profile_panel_slots():
    return {section_id:{"detail_row":2*(index//3),"profile_row":2*(index//3)+1,"column":index%3}
            for index,section_id in enumerate(PROFILE_IDS)}

def profile_legend_layout():
    return {"loc":"upper center","bbox_to_anchor":(.5,-.035),"bbox_inches":"tight",
            "ncol":4,"fontsize":8}

def platform_label_plan(sections):
    by_id={s["id"]:s for s in sections}; result={}
    for section_id,(label,text_xy) in PLATFORM_LABELS.items():
        if section_id in by_id:
            start=by_id[section_id]["start"]
            result[section_id]={"label":label,"text_xy":text_xy,
                "start_xy":(float(start["lon"]),float(start["lat"]))}
    return result

def report_context_notes(edge_directions,transects):
    translated={"sur":"sur","norte":"norte","oeste":"oeste","este":"este"}
    edges=", ".join(translated[e] for e in edge_directions)
    if "sur" in edge_directions:
        boundary=("P alcanza el borde sur a 41,5° N: la continuación de la plataforma hacia la costa catalana está al sur, "
                  "no solo al oeste. La comparación debe extender el dominio meridional.")
    else:
        boundary=f"P alcanza los bordes cardinales {edges or 'ninguno'}; el dominio puede censurar su continuidad."
    shift_text=[]
    parents=("roussillon_east_center","languedoc_sse_center","camargue_south_center")
    for level in (-60,-90,-120):
        selected=[r for r in transects if r["section_id"] in parents and int(r["level_m"])==level]
        if selected:
            greatest=max(selected,key=lambda r:float(r["front_displacement_vs_0m_m"]))
            area_name={"roussillon_east_center":"Rosellón","languedoc_sse_center":"Languedoc",
                       "camargue_south_center":"Camarga"}[greatest["section_id"]]
            shift_text.append(f"a {level} m, el mayor avance de las tres secciones es el de {area_name}")
    return [
        "El frente exterior se define como la última transición desde tierra continental conectada hacia agua conectada a semillas marinas a lo largo de la sección. No es el primer tramo seco desde el inicio: puede haber cruces secos previos, islas o agua interior.",
        "La clase de ganancia interior aplica z > L al agua basal no conectada a semillas. Es un umbral topográfico, no prueba de inundación real: no incorpora drenaje, barreras, mareas ni intercambio hidráulico.",
        boundary+" Para evitar doble cómputo, 004A posee celdas con centros latitudinales en [41,5°, 44,5°); el sector contiguo al sur posee centros <41,5°, incluidos los que estén al este de 2° E. Puede compartirse una franja como contexto visual, pero nunca sumarse dos veces.",
        "Los cambios posteriores afectan la cota: sedimentación añade material y puede elevar el fondo; erosión retira material y puede rebajarlo; subsidencia desplaza verticalmente el terreno. No se corrigen ni fechan estos procesos.",
        "Comparación sectorial, no promedio del golfo: "+"; ".join(shift_text)+".",
    ]

def _sha(data): return hashlib.sha256(data).hexdigest()

def dry_gain_metrics(z, valid, row_areas_km2, level_m):
    z, valid, areas=np.asarray(z),np.asarray(valid,dtype=bool),np.asarray(row_areas_km2)
    if z.ndim!=2 or valid.shape!=z.shape or areas.shape!=(z.shape[0],):
        raise ValueError("incompatible elevation, validity, or row-area shape")
    current=valid&(z>level_m); gain=valid&(z<=0)&current; initial=valid&(z>0)
    area=lambda mask: float(np.sum(np.count_nonzero(mask,axis=1)*areas))
    return {"gain_km2":area(gain),"dry_area_delta_km2":area(current)-area(initial),
            "gain_cells":int(np.count_nonzero(gain)),
            "dry_area_delta_cells":int(np.count_nonzero(current)-np.count_nonzero(initial))}

def science_hashes(run_dir):
    root=Path(run_dir)
    result={n:_sha((root/n).read_bytes()) for n in CSV_FILES if (root/n).is_file()}
    if (root/"grid.npz").is_file():
        with np.load(root/"grid.npz",allow_pickle=False) as a:
            for n in sorted(a.files):
                x=np.ascontiguousarray(a[n])
                head=(x.dtype.str+"|"+",".join(map(str,x.shape))+"|").encode()
                result["array:"+n]=_sha(head+x.tobytes())
    return result

def file_hashes(root,exclude=()):
    root,exclude=Path(root),set(exclude)
    return {p.relative_to(root).as_posix():_sha(p.read_bytes()) for p in sorted(root.rglob("*"))
            if p.is_file() and p.relative_to(root).as_posix() not in exclude}

def _csv(path):
    with Path(path).open(newline="",encoding="utf-8") as f: return list(csv.DictReader(f))

def _extent(lon,lat):
    dx,dy=float(np.diff(lon).mean()),float(np.diff(lat).mean())
    return lon[0]-dx/2,lon[-1]+dx/2,lat[0]-dy/2,lat[-1]+dy/2

def _base(ax,lon,lat):
    ax.set(xlim=BOUNDS[:2],ylim=BOUNDS[2:],xlabel="Longitud E (°)",ylabel="Latitud N (°)")
    ax.set_aspect(1/math.cos(math.radians(float(np.mean(lat)))),adjustable="box")
    ax.grid(alpha=.18,linewidth=.45)
    ax.annotate("N",xy=(5.76,44.15),xytext=(5.76,43.94),ha="center",
        arrowprops={"arrowstyle":"-|>","color":"black","lw":1.3},fontsize=10,fontweight="bold")
    width=50_000/(6_371_008.8*math.cos(math.radians(float(np.mean(lat)))))*180/math.pi
    ax.plot([2.18,2.18+width],[41.68,41.68],color="black",lw=3)
    ax.text(2.18+width/2,41.72,"50 km",ha="center",fontsize=8,
        bbox={"facecolor":"white","edgecolor":"none","alpha":.8})

def _save(fig,path):
    fig.savefig(path,dpi=170,facecolor="white",metadata={"Software":"004A G3"})
    plt.close(fig)

def _unpack(a,name,index,cols):
    return np.unpackbits(a[name][index],axis=-1,count=cols,bitorder="big").astype(bool)

def _level_mask(a,level,name):
    level_axis="g3_key_levels_m" if name.endswith("_8n_key_packed") else "levels_m"
    levels=a[level_axis].astype(int).tolist()
    return _unpack(a,name,levels.index(int(level)),a["longitude"].size)

def regional_class_masks(a,level):
    """Return disjoint wet-source classes used in area accounting and maps."""
    p=_level_mask(a,level,"g3_exposed_marine_masks_4n_packed")
    attached=_level_mask(a,level,"g3_mainland_attached_marine_masks_4n_packed")
    interior=_level_mask(a,level,"g3_interior_gain_masks_4n_packed")
    if np.any(attached&~p): raise ArithmeticError("attached marine cells must be a subset of P")
    if np.any(interior&p): raise ArithmeticError("interior gain and marine gain must be disjoint")
    return {"P":p,"A":attached,"insular":p&~attached,"interior":interior}

def rendered_class_budgets(a,level_rows):
    """Check every four-neighbour raster class against the reported weighted areas."""
    row_areas=np.asarray(a["row_areas_km2"],dtype=float)
    levels=np.asarray(a["levels_m"],dtype=int)
    by_level={int(row["level_m"]):row for row in level_rows}
    result={}
    for level in KEY_LEVELS:
        if level not in by_level or level not in levels:
            raise ArithmeticError(f"missing raster or CSV level {level}")
        masks=regional_class_masks(a,level)
        areas={name:float(np.sum(np.count_nonzero(mask,axis=1)*row_areas))
               for name,mask in masks.items()}
        for key,column in (("P","marine_exposed_P_km2"),("A","mainland_attached_A_km2"),
                           ("insular","insular_exposed_marine_km2"),
                           ("interior","interior_wet_gain_km2")):
            expected=float(by_level[level][column])
            if not math.isclose(areas[key],expected,rel_tol=0,abs_tol=1e-8):
                raise ArithmeticError(f"rendered {key} mask at {level} m weighs {areas[key]}, CSV says {expected}")
        result[level]={"P_km2":areas["P"],"A_km2":areas["A"],
                       "insular_km2":areas["insular"],"interior_km2":areas["interior"]}
    return result

def _draw_control(a,sections,dest):
    lon,lat=a["longitude"],a["latitude"]; z=np.ma.array(a["elevation_m"],mask=a["elevation_mask"])
    fig,ax=plt.subplots(figsize=(13,8))
    im=ax.imshow(z,origin="lower",extent=_extent(lon,lat),cmap="terrain",vmin=-2500,vmax=1800)
    ax.contour(lon,lat,z,levels=[0],colors="#172327",linewidths=.7)
    from prepare_g1 import LAND_CONTROLS,DEEP_SEEDS,DELTA_CONTROL
    for pts,mark,color,label in ((LAND_CONTROLS,"o","#c21f30","Ancla continental"),
                                (DEEP_SEEDS,"*","#072b5c","Semilla marina")):
        for i,(name,xy) in enumerate(pts.items()):
            ax.scatter(*xy,marker=mark,s=90,c=color,edgecolors="white",
                       label=label if i==0 else None,zorder=8)
            spanish={"Roussillon":"Rosellón","Rhone_delta":"Delta del Ródano",
                "western_open_water":"Semilla marina oeste","central_open_water":"Semilla marina central",
                "eastern_open_water":"Semilla marina este"}.get(name,name.replace("_"," "))
            offset=(-7,5) if name=="eastern_open_water" else (5,5)
            align="right" if name=="eastern_open_water" else "left"
            ax.annotate(spanish,xy,xytext=offset,textcoords="offset points",ha=align,fontsize=7,
                        bbox={"facecolor":"white","alpha":.78,"edgecolor":"none"})
    ax.scatter(*DELTA_CONTROL,marker="D",s=72,c="#f5cb36",edgecolors="black",label="Control del delta")
    for s in sections:
        ax.plot([s["start"]["lon"],s["end"]["lon"]],[s["start"]["lat"],s["end"]["lat"]],
                color="#222",alpha=.55,lw=.7)
    ax.legend(loc="upper left",fontsize=8); ax.set_title("Golfo de León · control moderno y secciones congeladas · GEBCO 2026")
    _base(ax,lon,lat); fig.colorbar(im,ax=ax,shrink=.82,label="Elevación (m)")
    fig.text(.08,.02,"La conexión marina requiere semillas profundas; tocar el borde no basta.")
    _save(fig,dest)

def _draw_comparison(a,dest):
    lon,lat,z=a["longitude"],a["latitude"],a["elevation_m"]; valid=~a["elevation_mask"].astype(bool)
    colors=["#d9d4c7","#93a75e","#173e70","#54a9bf","#d9a441","#cb7250","#75a7a5","#b8b8b8"]
    cmap=ListedColormap(colors)
    mainland0=_unpack(a,"g3_mainland_connected_masks_4n_packed",0,lon.size)
    fig,axes=plt.subplots(2,2,figsize=(14,11))
    fig.subplots_adjust(left=.08,right=.96,top=.93,bottom=.15,wspace=.26,hspace=.24)
    for ax,level in zip(axes.flat,KEY_LEVELS):
        p=_level_mask(a,level,"g3_exposed_marine_masks_4n_packed")
        attached=_level_mask(a,level,"g3_mainland_attached_marine_masks_4n_packed")
        interior=_level_mask(a,level,"g3_interior_gain_masks_4n_packed")
        sea0=a["g3_baseline_sea_4n"].astype(bool)
        interior0=a["g3_interior_water_4n"].astype(bool)
        cls=np.full(z.shape,3,dtype=np.uint8)
        cls[valid&(z>0)&mainland0]=0
        cls[valid&(z>0)&~mainland0]=1
        cls[sea0]=2; cls[interior0]=3
        cls[p&~attached]=4; cls[attached]=5; cls[interior]=6; cls[~valid]=7
        ax.imshow(cls,origin="lower",extent=_extent(lon,lat),cmap=cmap,vmin=0,vmax=7)
        ax.contour(lon,lat,np.ma.array(z,mask=~valid),levels=[0],colors="#111",linewidths=.5)
        ax.set_title(f"Nivel {level} m"); _base(ax,lon,lat)
    labels=["Continente actual","Islas actuales","Mar","Agua interior I0",
            "Tierra insular nueva","Plataforma marina emergida adjunta",
            "Ganancia interior","Sin dato"]
    fig.legend(handles=[plt.Rectangle((0,0),1,1,color=c,label=l) for c,l in zip(colors,labels)],
               loc="lower center",bbox_to_anchor=(.5,.015),ncol=4,fontsize=8)
    fig.suptitle("Comparación a escala común; P, A y ganancia interior"); _save(fig,dest)

def _draw_platform(a,sections,dest):
    lon,lat,raw=a["longitude"],a["latitude"],a["elevation_m"]; valid=~a["elevation_mask"].astype(bool)
    z=np.ma.array(raw,mask=~valid); p=_level_mask(a,-120,"g3_exposed_marine_masks_4n_packed")
    attached=_level_mask(a,-120,"g3_mainland_attached_marine_masks_4n_packed")
    interior=_level_mask(a,-120,"g3_interior_gain_masks_4n_packed")
    mainland0=_unpack(a,"g3_mainland_connected_masks_4n_packed",0,lon.size)
    cls=np.full(raw.shape,3,dtype=np.uint8)
    cls[valid&(raw>0)&mainland0]=0; cls[valid&(raw>0)&~mainland0]=1
    cls[a["g3_baseline_sea_4n"].astype(bool)]=2
    cls[a["g3_interior_water_4n"].astype(bool)]=3
    cls[p&~attached]=4; cls[attached]=5; cls[interior]=6; cls[~valid]=7
    colors=["#d9d4c7","#93a75e","#173e70","#54a9bf","#d9a441","#cb7250","#75a7a5","#c5c5c5"]
    fig,ax=plt.subplots(figsize=(14,8.5))
    fig.subplots_adjust(left=.08,right=.76,top=.9,bottom=.1)
    ax.imshow(cls,origin="lower",extent=_extent(lon,lat),cmap=ListedColormap(colors),vmin=0,vmax=7)
    ax.contour(lon,lat,z,levels=[0],colors="#101820",linewidths=1.5,linestyles="-")
    ax.contour(lon,lat,z,levels=[-120],colors="#ff2b83",linewidths=2.2,linestyles="--")
    import matplotlib.patheffects as path_effects
    label_plan=platform_label_plan(sections)
    for s in sections:
        line,=ax.plot([s["start"]["lon"],s["end"]["lon"]],
                      [s["start"]["lat"],s["end"]["lat"]],color="#fff700",lw=1.15,zorder=7)
        line.set_path_effects([path_effects.Stroke(linewidth=2.7,foreground="#202020"),path_effects.Normal()])
    for item in label_plan.values():
        ax.annotate(item["label"],xy=item["start_xy"],xytext=item["text_xy"],textcoords="data",
            ha="center",va="center",fontsize=9,color="#111",weight="bold",
            bbox={"facecolor":"white","edgecolor":"#202020","alpha":.96,"pad":3},
            arrowprops={"arrowstyle":"-","color":"#111","lw":1.0,
                        "connectionstyle":"angle3,angleA=0,angleB=90"},zorder=10)
    ax.set_title("Plataforma marina emergida a −120 m · costa moderna y contorno −120 m"); _base(ax,lon,lat)
    from matplotlib.lines import Line2D
    handles=[plt.Rectangle((0,0),1,1,color=c,label=l) for c,l in zip(
        colors,("Continente actual","Islas actuales","Mar","Agua interior I0",
                "Tierra insular nueva","Plataforma marina emergida adjunta","Ganancia interior","Sin dato"))]
    handles += [Line2D([0],[0],color="#101820",lw=1.5,ls="-",label="Línea de costa moderna (0 m)"),
                Line2D([0],[0],color="#ff2b83",lw=2.2,ls="--",label="Contorno −120 m"),
                Line2D([0],[0],color="#fff700",lw=1.5,path_effects=[path_effects.Stroke(linewidth=2.7,foreground="#202020"),path_effects.Normal()],label="Secciones fijas")]
    ax.legend(handles=handles,loc="center left",bbox_to_anchor=(1.02,.5),fontsize=7.5,
              framealpha=.96,borderaxespad=0.)
    _save(fig,dest)

def _draw_profiles(root,dest):
    profiles,transects=_csv(root/"profiles.csv"),_csv(root/"transects.csv")
    palette={0:"#173e70",16:"#3d9b8e",17:"#ef9f32",40:"#bb5348",44:"#865a9a"}
    level_colors={0:"#111111",-60:"#db6f22",-90:"#8f4aa8",-120:"#178454"}
    slots=profile_panel_slots()
    fig,axes=plt.subplots(6,3,figsize=(18,16),constrained_layout=True,
        gridspec_kw={"height_ratios":[.55,1.35,.55,1.35,.55,1.35]})
    for sid,slot in slots.items():
        rows=[r for r in profiles if r["section_id"]==sid and int(r["level_m"])==0 and int(r["neighbors"])==4]
        detail=axes[slot["detail_row"],slot["column"]]
        ax=axes[slot["profile_row"],slot["column"]]
        names={"roussillon_east":"Rosellón, este","languedoc_sse":"Languedoc, sureste",
               "camargue_south":"Camarga, sur"}
        parent=sid.rsplit("_",2)[0] if "offset" in sid else sid.rsplit("_",1)[0]
        title=names.get(parent,parent.replace("_"," "))
        suffix="central" if sid.endswith("_center") else ("−5 km" if sid.endswith("_minus") else "+5 km")
        if rows:
            x=np.array([float(r["distance_start_m"])/1000 for r in rows]); y=np.array([float(r["elevation_m"]) for r in rows])
            tids=[int(r["tid"]) if r["tid"] else -1 for r in rows]
            for profile_ax in (detail,ax):
                profile_ax.plot(x,y,color="#555",lw=.7,zorder=3)
                profile_ax.scatter(x,y,c=[palette.get(t,"#888") for t in tids],s=4,zorder=4)
                profile_ax.axhline(0,color="#111",lw=.7)
                profile_ax.axhline(-120,color="#193d62",lw=.75,ls="--")
                profile_ax.grid(alpha=.18)
            detail.set_ylim(-180,240)
            detail.set_title(f"{title} · {suffix} · detalle litoral",fontsize=9,pad=3)
            detail.set_ylabel("Detalle (m)")
            detail.tick_params(labelbottom=False,labelsize=7)
            ax.set_ylim(min(-1500,float(np.nanmin(y))-100),max(300,float(np.nanmax(y))+100))
            ax.set_title(f"{title} · {suffix} · perfil completo",fontsize=9,pad=3)
            ax.set_xlabel("Distancia desde inicio (km)")
            ax.set_ylabel("Elevación (m)")
        for r in transects:
            if r["section_id"]==sid and int(r["level_m"]) in KEY_LEVELS and r["front_distance_from_start_m"]:
                level=int(r["level_m"])
                xfront=float(r["front_distance_from_start_m"])/1000
                for profile_ax in (detail,ax):
                    profile_ax.axvline(xfront,lw=.85,color=level_colors[level],alpha=.9)
    from matplotlib.lines import Line2D
    handles=[Line2D([0],[0],color=color,lw=1.2,label=f"Frente {level} m")
             for level,color in level_colors.items()]
    legend_layout=profile_legend_layout()
    bbox_inches=legend_layout.pop("bbox_inches")
    fig.legend(handles=handles,**legend_layout)
    fig.suptitle("Perfiles a escala batimétrica completa y detalle litoral en fila separada; líneas = último frente continental",fontsize=14)
    fig.savefig(dest,dpi=170,facecolor="white",bbox_inches=bbox_inches,
                metadata={"Software":"004A G3"})
    plt.close(fig)

def _draw_surface(a,root,dest):
    lon,lat=a["longitude"],a["latitude"]; z=np.ma.array(a["elevation_m"],mask=a["elevation_mask"])
    fig,(ax,curve)=plt.subplots(1,2,figsize=(15,7),gridspec_kw={"width_ratios":[1.35,1]})
    im=ax.imshow(z,origin="lower",extent=_extent(lon,lat),cmap="terrain",vmin=-1800,vmax=900)
    cs=ax.contour(lon,lat,z,levels=[-120,-90,-60,-40,-20,0],
        colors=["#163b5d","#245a78","#367e8d","#5a9c8b","#9aa56d","#292b24"])
    ax.clabel(cs,fmt=lambda v:f"{v:g} m",fontsize=8); ax.set_title("Relieve e isóbatas GEBCO 2026")
    _base(ax,lon,lat); fig.colorbar(im,ax=ax,shrink=.82,label="Elevación (m)")
    rows=_csv(Path(root)/"levels.csv"); x=np.array([int(r["level_m"]) for r in rows])
    series=(("Ganancia seca total","total_dry_gain_km2","#232323"),
            ("P: plataforma marina emergida","marine_exposed_P_km2","#1572a1"),
            ("A: adjunta al continente","mainland_attached_A_km2","#cb553c"),
            ("Ganancia interior","interior_wet_gain_km2","#4c956c"))
    for label,key,color in series:
        curve.plot(x,[float(r[key]) for r in rows],label=label,color=color,lw=1.6)
    curve.set(title="Área emergida frente al nivel relativo",xlabel="Nivel relativo del mar (m)",
              ylabel="Área (km²)")
    curve.grid(alpha=.22); curve.legend(fontsize=7,loc="upper left"); curve.invert_xaxis()
    fig.suptitle("Golfo de León · superficie e historia geométrica por nivel")
    _save(fig,dest)

def _fmt(v,n=2):
    if v in ("",None): return "—"
    return f"{float(v):,.{n}f}".replace(",","X").replace(".",",").replace("X",".")

def _report(root,layers,fingerprints):
    levels,sections,sensitivity=(_csv(root/"levels.csv"),_csv(root/"transects.csv"),
                                  _csv(root/"sensitivity.csv"))
    profiles=_csv(root/"profiles.csv")
    selection=json.loads((root/"selection_frozen.json").read_text(encoding="utf-8"))
    by={int(r["level_m"]):r for r in levels}
    with np.load(root/"grid.npz",allow_pickle=False) as archive:
        grid={"lat":archive["latitude"],"lon":archive["longitude"],
              "elevation":archive["elevation_m"],"elevation_mask":archive["elevation_mask"],
              "tid":archive["tid"],"tid_mask":archive["tid_mask"]}
        from prepare_g1 import LAND_CONTROLS,DEEP_SEEDS,DELTA_CONTROL,_sample
        controls=[]
        for role,points in (("Ancla continental",LAND_CONTROLS),("Semilla marina",DEEP_SEEDS)):
            controls.extend(_sample(grid,xy,name,role) for name,xy in points.items())
        controls.append(_sample(grid,DELTA_CONTROL,"Control delta Ródano","Control delta"))
        edge_mask=regional_class_masks(archive,-120)["P"]
        edges=[name for name,edge in (("sur",edge_mask[0,:]),("norte",edge_mask[-1,:]),
                    ("oeste",edge_mask[:,0]),("este",edge_mask[:,-1])) if np.any(edge)]
    out=["# Golfo de León: plataforma expuesta y conectividad costera","",
      f"> **A −120 m emergen {_fmt(by[-120]['marine_exposed_P_km2'])} km² de plataforma marina (P), "
      f"de los que {_fmt(by[-120]['mainland_attached_A_km2'])} km² quedan adjuntos al continente (A).** "
      f"Desplazamiento respecto a 0 m: Rosellón {_fmt(float(next(r for r in sections if r['section_id']=='roussillon_east_center' and int(r['level_m'])==-120)['front_displacement_vs_0m_m'])/1000)} km; "
      f"Languedoc {_fmt(float(next(r for r in sections if r['section_id']=='languedoc_sse_center' and int(r['level_m'])==-120)['front_displacement_vs_0m_m'])/1000)} km; "
      f"Camarga {_fmt(float(next(r for r in sections if r['section_id']=='camargue_south_center' and int(r['level_m'])==-120)['front_displacement_vs_0m_m'])/1000)} km.","",
      "Mide conectividad geométrica potencial en relieve moderno GEBCO 2026. No fecha la exposición, reconstruye paleodeltas ni demuestra movilidad humana.","",
      "## Método y escala","",
      "- Rejilla nativa de 15 segundos, 720 × 960 celdas, 2–6° E y 41,5–44,5° N; elevación en metros, positiva hacia arriba. A 43° N, cada píxel mide aproximadamente 463 m N–S × 339 m E–O; área esférica nativa por fila.",
      "- Celdas secas: estrictamente z > L; igualdad permanece húmeda. Nodata y ceros válidos se separan.",
      "- S0 es agua z ≤ 0 conectada a semillas profundas; I0 es el agua basal restante. El borde no define mar.",
      "- P = S0∩D(L); A = P conectado a anclas por 4 vecinos; insular = P−A; interior = I0∩D(L).",
      "- Ganancia seca contada directamente desde celdas inicialmente húmedas, contrastada con el cambio total de área seca.",
      "- Frentes por intervalos métricos de borde a borde; distancia desde origen y tramo seco final se separan. TID es fuente, no error vertical.","",
      "## Controles fijos y TID","","| Control | Función | Lon °E | Lat °N | Elevación m | TID |","|---|---|---:|---:|---:|---:|"]
    for c in controls:
        out.append("| "+" | ".join([c["name"],c["role"],_fmt(c["lon"],5),_fmt(c["lat"],5),
                   _fmt(c["elevation_m"],1),"—" if c["tid"] is None else str(c["tid"])])+" |")
    out.append("Las anclas representan terreno continental moderno seco; las semillas están en agua profunda conectada, no en el borde del recorte. El punto del delta del Ródano es control de contexto, no una línea de costa paleogeográfica.")
    out += ["",
      "## Presupuesto regional","","| Nivel m | Ganancia desde agua km² | Δ área seca km² | P km² | A km² | A/P | Insular km² | Interior km² |","|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for l in KEY_LEVELS:
        r=by[l]; frac="—" if not r["attached_fraction_of_P"] else _fmt(float(r["attached_fraction_of_P"])*100,1)+" %"
        out.append("| "+" | ".join([str(l),_fmt(r["total_dry_gain_km2"]),_fmt(r["dry_area_delta_km2"]),
            _fmt(r["marine_exposed_P_km2"]),
            _fmt(r["mainland_attached_A_km2"]),frac,_fmt(r["insular_exposed_marine_km2"]),_fmt(r["interior_wet_gain_km2"])])+" |")
    primary=["roussillon_east_center","languedoc_sse_center","camargue_south_center"]
    out+=["","## Secciones: desplazamiento del frente desde 0 m","","| Nivel m | Rosellón km | Languedoc km | Camarga km |","|---:|---:|---:|---:|"]
    for l in KEY_LEVELS:
        vals=[next(r for r in sections if r["section_id"]==sid and int(r["level_m"])==l)["front_displacement_vs_0m_m"] for sid in primary]
        out.append("| "+" | ".join([str(l),*[_fmt(float(v)/1000) for v in vals]])+" |")
    out += ["",*report_context_notes(edges,sections)]
    out+=["","### Sensibilidad regional por vecindad","","| Nivel m | Vecinos | P km² | A km² | A/P | Insular km² | Interior km² |","|---:|---:|---:|---:|---:|---:|---:|"]
    for row in sensitivity:
        if row["section_id"]=="roussillon_east_center":
            frac="—" if not row["attached_fraction_of_P"] else _fmt(float(row["attached_fraction_of_P"])*100,1)+" %"
            out.append("| "+" | ".join([row["level_m"],row["neighbors"],_fmt(row["marine_exposed_P_km2"]),
              _fmt(row["mainland_attached_A_km2"]),frac,_fmt(row["insular_exposed_marine_km2"]),
              _fmt(row["interior_wet_gain_km2"])])+" |")
    final_rows=[r for r in sections if int(r["level_m"])==-120]
    out+=["","### Nueve perfiles fijos: desplazamiento y tramo seco a −120 m","",
          "| Sección | Offset m | Desplazamiento desde 0 km | Tramo seco continuo desde inicio km |",
          "|---|---:|---:|---:|"]
    for row in final_rows:
        out.append("| "+" | ".join([row["section_id"],row["offset_m"],
                   _fmt(float(row["front_displacement_vs_0m_m"])/1000),
                   _fmt(float(row["continuous_dry_from_start_m"])/1000)])+" |")
    out+=["","### TID a ambos lados del frente a −120 m","","| Sección | TID seco | TID marino | Razón si no disponible |","|---|---:|---:|---|"]
    for row in final_rows:
        out.append("| "+" | ".join([row["section_id"],row["front_tid_land"] or "—",
                   row["front_tid_ocean"] or "—",row["front_reason"] or "—"])+" |")
    no_front=[r for r in sections if r["front_reason"]]
    out += ["","### Secciones sin frente oceánico exterior","",
            f"{len(no_front)} filas de nivel no encuentran una transición continental hacia mar sembrado; el resto de cada sección sigue siendo utilizable. `usable` continúa verdadero porque solo falta ese frente. Razón registrada: `no_seeded_ocean_facing_continental_front`.",
            "","| Sección | Nivel m | Usable | Razón del frente |","|---|---:|:---:|---|"]
    for row in no_front:
        out.append("| "+" | ".join([row["section_id"],row["level_m"],row["usable"],row["front_reason"]])+" |")
    l4=[r for r in profiles if r["section_id"]=="languedoc_sse_center" and r["level_m"]=="0" and r["neighbors"]=="4"]
    l8=[r for r in profiles if r["section_id"]=="languedoc_sse_center" and r["level_m"]=="0" and r["neighbors"]=="8"]
    end4=max((r for r in l4 if r["interval_class"]=="dry_mainland_connected"),key=lambda r:int(r["sequence"]))
    end8=max((r for r in l8 if r["interval_class"]=="dry_mainland_connected"),key=lambda r:int(r["sequence"]))
    ls=next(r for r in sensitivity if r["section_id"]=="languedoc_sse_center" and r["level_m"]=="0" and r["neighbors"]=="8")
    delta=float(ls["front_shift_vs_4n_m"])
    out += ["",f"En el transecto central de Languedoc a 0 m, la regla 8 vecinos desplaza el frente {_fmt(delta/1000,3)} km: "
      f"{_fmt(float(ls['front_distance_from_start_m'])/1000)} km desde origen frente a "
      f"{_fmt((float(ls['front_distance_from_start_m'])-delta)/1000)} km con 4 vecinos. "
      f"El último intervalo seco conectado en la sección es la secuencia {end4['sequence']} "
      f"(fila {end4['row']}, columna {end4['col']}, {end4['elevation_m']} m) bajo 4 vecinos; "
      f"8 vecinos conecta hasta secuencia {end8['sequence']} (fila {end8['row']}, columna {end8['col']}, "
      f"{end8['elevation_m']} m, TID {end8['tid']}). La línea cruza agua entre ambos intervalos; "
      "en la máscara bidimensional, la franja seca distal queda conectada por diagonales bajo 8 vecinos "
      "pero no bajo 4. A −60, −90 y −120 m ambos frentes centrales coinciden; no se movieron secciones.",
      "",
      "Tres perfiles primarios y seis offsets ±5 km se congelaron con controles modernos solamente. Se conservan todos los cruces secos. transects.csv informa distancia desde inicio, tramo continuo seco, extremos, TID a ambos lados y motivo si falta frente.",
      "","La sensibilidad 4/8 vecinos incluye áreas y las nueve secciones a 0, −60, −90 y −120 m. Conectividad diagonal de 8 vecinos puede incorporar celdas que no enlazan por lado bajo 4 vecinos; la tabla permite localizar diferencias de Languedoc sin mover secciones. Los offsets expresan variación local, no incertidumbre estadística.",
      "","## TID y proveniencia","","TID 0: tierra; 16: sensor óptico; 17: combinación de métodos directos; 40: predicción; 44: restringido por sondeos con interpolación gravimétrica. TID describe la fuente, no el error vertical; se conserva el identificador corto de la fuente.",
      "","GEBCO Bathymetric Compilation Group 2026 (2026). The GEBCO_2026 Grid - a continuous terrain model for oceans and land at 15 arc-second intervals. doi:10.5285/4f68d5c7-45eb-f999-e063-7086abc036fa. No apto para navegación.",
      "","## Límites","","- La máscara P a −120 m toca el borde cardinal. Componentes que alcanzan ese borde se censuran; no se completan artificialmente.",
      "- La desembocadura, lagunas y estuarios de la Camarga son ambiguos en una rejilla de elevación sin red de drenaje ni barreras hidráulicas; no se modela flujo ni se reconstruye el paleodelta.",
      "- Resolución, celdas nativas y regla de vecindad condicionan el enlace geométrico; no implica transitabilidad. No se infiere presencia humana ni error vertical.",
      "","## Proveniencia auditable","",f"- DOI superficie: {layers['elevation']['global_attributes'].get('identifier_product_doi')}.",
      f"- DOI TID de metadata local: {layers['tid']['global_attributes'].get('identifier_product_doi')}.",
      "- Fuentes, código y huellas: products.json; el estado final, si se sella, queda en manifest.json.",
      "","## Figuras","","- [Control moderno y secciones congeladas](control.png)","- [Comparativa en 0, −60, −90 y −120 m](comparativa.png)",
      "- [Plataforma marina emergida a −120 m](plataforma_120m.png)","- [Perfiles y todos los cruces](perfiles.png)",
      "- [Superficie, isóbatas y curvas de área](superficie.png)",
      "","Las coordenadas se eligieron con control moderno: cada sección parte de tierra continental seca, cruza aproximadamente normal a la llanura y termina en mar abierto, conectado a semillas profundas y con extremo por debajo de −120 m. Los offsets ±5 km representan variación local, no incertidumbre estadística.",
      "","| Sección primaria | Inicio lon, lat | Final lon, lat | Justificación congelada |","|---|---|---|---|"]
    for section in selection["sections"]:
        if int(section["offset_m"])==0:
            out.append("| "+" | ".join([section["id"],
                f"{_fmt(section['start']['lon'],5)}, {_fmt(section['start']['lat'],5)}",
                f"{_fmt(section['end']['lon'],5)}, {_fmt(section['end']['lat'],5)}",
                section.get("rationale_es","Sección fija transversal")])+" |")
    final_displacements=[abs(float(r["front_displacement_vs_0m_m"])/1000) for r in final_rows]
    out.append("")
    out.append(f"El rango absoluto de desplazamientos entre los nueve perfiles a −120 m es {_fmt(min(final_displacements))}–{_fmt(max(final_displacements))} km.")
    out += ["","La ejecución y sus resultados permanecen reproducibles desde README.md; el estado se consulta en products.json y, tras sellado, manifest.json."]
    out.insert(out.index("## Límites")+2,
               "- A −120 m, P alcanza el borde cardinal: "+(", ".join(edges) if edges else "ninguno")+".")
    (root/"informe.md").write_text("\n".join(out)+"\n",encoding="utf-8")

def write_products(run_dir,arrays,layers,fingerprints):
    root=Path(run_dir)
    with np.load(root/"grid.npz",allow_pickle=False) as a:
        render_budgets=rendered_class_budgets(a,_csv(root/"levels.csv"))
        selection=json.loads((root/"selection_frozen.json").read_text(encoding="utf-8"))
        _draw_control(a,selection["sections"],root/FIGURES[0]); _draw_comparison(a,root/FIGURES[1])
        _draw_platform(a,selection["sections"],root/FIGURES[2]); _draw_profiles(root,root/FIGURES[3])
        _draw_surface(a,root,root/FIGURES[4])
    _report(root,layers,fingerprints)
    code=Path(__file__).parent
    code_hashes={n:_sha((code/n).read_bytes()) for n in (
        "analysis.py","reader.py","run_g2.py","run_g3.py","products.py","transects.py",
        "transects.json","freeze_sections.py","prepare_g1.py","ceda_opendap.py",
        "compare_g3.py","verify_g3.py","audit_g3.py","seal.py","test_analysis.py","test_numerics.py","test_g3.py","README.md")}
    repo=code.parents[1]
    lock=repo/"experiments/003_gebco/uv.lock"
    code_hashes["experiments/003_gebco/uv.lock"]=_sha(lock.read_bytes())
    raw=root.parents[2]/"data/raw/gebco_2026/gulf_of_lion"
    source={p.name:{"sha256":_sha(p.read_bytes()),"bytes":p.stat().st_size} for p in sorted(raw.glob("*")) if p.is_file()}
    local_inputs={p.name:{"sha256":_sha(p.read_bytes()),"bytes":p.stat().st_size}
                  for p in sorted((root/"netcdf").glob("*")) if p.is_file()}
    try:
        import matplotlib, netCDF4
        environment={"python":sys.version.split()[0],"platform":platform.platform(),
                     "numpy":np.__version__,"matplotlib":matplotlib.__version__,
                     "netCDF4":netCDF4.__version__}
    except ImportError:
        environment={"python":sys.version.split()[0],"platform":platform.platform()}
    evidence={"status":"g3_partial_unsealed","created_utc":datetime.now(timezone.utc).isoformat(),
      "source_fingerprints":fingerprints,"source_layers":layers,"raw_source_files":source,
      "converted_input_files":local_inputs,"code_sha256":code_hashes,
      "environment":environment,
      "acquisition":{"provider":"CEDA public anonymous OPeNDAP DAP2 bounded subsets",
        "acquired_utc":"not recorded in the source materials; intentionally not inferred from filesystem mtime",
        "product_date_created":"2026-04-17","bounds_wesn":list(BOUNDS),
        "source_index_spans":{"latitude":"31560:1:32279","longitude":"43680:1:44639"},
        "subset_urls":{"elevation":"https://dap.ceda.ac.uk/thredds/dodsC/bodc/gebco/global/gebco_2026/ice_surface_elevation/netcdf/GEBCO_2026.nc.dods?elevation%5B31560:1:32279%5D%5B43680:1:44639%5D",
          "tid":"https://dap.ceda.ac.uk/thredds/dodsC/bodc/gebco/global/gebco_2026/type_identifier_grid/netcdf/gebco_2026_tid.nc.dods?tid%5B31560:1:32279%5D%5B43680:1:44639%5D"},
        "raw_directory":"data/raw/gebco_2026/gulf_of_lion/"},
      "science_sha256":science_hashes(root),"figure_files_sha256":{n:_sha((root/n).read_bytes()) for n in FIGURES},
      "rendered_class_budgets_km2":render_budgets,
      "report_sha256":_sha((root/"informe.md").read_bytes()),
      "analysis":{"bounds_wesn":list(BOUNDS),"shape":list(arrays["elevation"].shape),"level_count":121,
        "sensitivity_levels_m":list(KEY_LEVELS),"dry_rule":"valid z > level; equality is wet",
        "gain_rule":"valid z <= 0 and z > level, counted per row before area weighting",
        "area_method":"spherical cell area by latitude row; see NPZ row_areas_km2",
        "connectivity":"4-neighbor primary; 8-neighbor sensitivity",
        "sections":[s["id"] for s in selection["sections"]],
        "selection_sha256":_sha((root/"selection_frozen.json").read_bytes())},
      "status_note":"Partial unsealed run; visual inspection, independent audit and exact two-run comparison are required before finalization."}
    (root/"products.json").write_text(json.dumps(evidence,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    return evidence

def seal_manifest(run_dir,*,independent_audit_confirmed=False):
    root=Path(run_dir); mp=root/"manifest.json"
    if mp.exists(): raise FileExistsError(mp)
    if not independent_audit_confirmed: raise PermissionError("explicit human confirmation of independent audit is required")
    ep,ap=root/"products.json",root/"audit.json"
    if not ep.is_file() or not ap.is_file(): raise PermissionError("products.json and audit.json are required")
    evidence,audit=json.loads(ep.read_text()),json.loads(ap.read_text()); hashes=science_hashes(root)
    if evidence.get("status")!="g3_partial_unsealed" or evidence.get("science_sha256")!=hashes:
        raise ValueError("science inputs/products changed after evidence was recorded")
    if not (root/"g2_partial.json").is_file() or not (root/"g3_partial.json").is_file():
        raise ValueError("both partial provenance records are required")
    selection_hash=evidence.get("analysis",{}).get("selection_sha256")
    if not (root/"selection_frozen.json").is_file() or _sha((root/"selection_frozen.json").read_bytes())!=selection_hash:
        raise ValueError("frozen section selection changed after evidence was recorded")
    for name,expected in evidence.get("figure_files_sha256",{}).items():
        if not (root/name).is_file() or _sha((root/name).read_bytes())!=expected:
            raise ValueError(f"figure changed after evidence was recorded: {name}")
    if _sha((root/"informe.md").read_bytes())!=evidence.get("report_sha256"):
        raise ValueError("report changed after evidence was recorded")
    code=Path(__file__).parent
    for name,expected in evidence.get("code_sha256",{}).items():
        path=code/name if name.endswith(".py") or name in ("transects.json","README.md") else root.parents[2]/name
        if not path.is_file() or _sha(path.read_bytes())!=expected:
            raise ValueError(f"code or environment lock changed after evidence was recorded: {name}")
    raw=root.parents[2]/"data/raw/gebco_2026/gulf_of_lion"
    for name,item in evidence.get("raw_source_files",{}).items():
        if not (raw/name).is_file() or _sha((raw/name).read_bytes())!=item["sha256"]:
            raise ValueError(f"raw source changed after evidence was recorded: {name}")
    for name,item in evidence.get("converted_input_files",{}).items():
        if not (root/"netcdf"/name).is_file() or _sha((root/"netcdf"/name).read_bytes())!=item["sha256"]:
            raise ValueError(f"converted input changed after evidence was recorded: {name}")
    if audit.get("status")!="passed" or audit.get("science_sha256")!=hashes:
        raise PermissionError("audit is not a pass for this exact science hash set")
    if not audit.get("visual_review_passed") or not audit.get("cross_run_match_passed"):
        raise PermissionError("visual review and exact two-run comparison are required")
    run_record=json.loads((root/"g3_partial.json").read_text())
    manifest={"schema":"paleoearth.gulf-of-lion/manifest-v1","status":"sealed",
      "sealed_utc":datetime.now(timezone.utc).isoformat(),"run_created_utc":evidence.get("created_utc"),
      "timings_seconds":run_record.get("timings_seconds"),"environment":evidence.get("environment"),
      "acquisition":evidence.get("acquisition"),"source_fingerprints":evidence.get("source_fingerprints"),
      "raw_source_files":evidence.get("raw_source_files"),"converted_input_files":evidence.get("converted_input_files"),
      "code_sha256":evidence.get("code_sha256"),"selection_sha256":selection_hash,
      "science_sha256":hashes,"products_sha256":_sha(ep.read_bytes()),"audit_sha256":_sha(ap.read_bytes()),
      "files_sha256":file_hashes(root,("manifest.json",))}
    with mp.open("x",encoding="utf-8") as f:
        json.dump(manifest,f,indent=2,sort_keys=True); f.write("\n")
    return manifest
