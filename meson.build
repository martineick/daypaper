project('daypaper', version: '1.0', license: 'GPL-3.0-or-later', meson_version: '>= 1.0')

app_id = 'io.github.martineick.daypaper'
prefix = get_option('prefix')
datadir = get_option('datadir')
pkgdatadir = datadir / 'daypaper'

gnome = import('gnome')
i18n = import('i18n')
python = import('python').find_installation('python3', modules: ['gi', 'PIL'])

config = configuration_data({
  'python': python.full_path(),
  'app_id': app_id,
  'version': meson.project_version(),
  'bindir': prefix / get_option('bindir'),
  'pkgdatadir': prefix / pkgdatadir,
  'localedir': prefix / get_option('localedir'),
})

configure_file(input: 'src/daypaper.in', output: 'daypaper', configuration: config,
  install: true, install_dir: get_option('bindir'), install_mode: 'rwxr-xr-x')

sources = files(
  'src/__init__.py', 'src/convert.py', 'src/heif.py', 'src/library.py', 'src/main.py',
  'src/metadata.py', 'src/slideshow.py', 'src/solar.py', 'src/wallpaper.py',
  'src/window.py', 'src/worker.py')
install_data(sources, install_dir: pkgdatadir / 'daypaper')

gnome.compile_resources(app_id, 'data' / app_id + '.gresource.xml',
  source_dir: 'data', gresource_bundle: true, install: true, install_dir: pkgdatadir)

desktop = configure_file(input: 'data' / app_id + '.desktop.in', output: app_id + '.desktop',
  configuration: config, install: true, install_dir: datadir / 'applications')
metainfo = files('data' / app_id + '.metainfo.xml')
install_data(metainfo, install_dir: datadir / 'metainfo')
install_data('data' / app_id + '.gschema.xml', install_dir: datadir / 'glib-2.0' / 'schemas')
install_data('data/icons' / app_id + '.svg',
  install_dir: datadir / 'icons/hicolor/scalable/apps')
install_data('data/icons' / app_id + '-symbolic.svg',
  install_dir: datadir / 'icons/hicolor/symbolic/apps')

# Units go beside the rest of the data for a home install, where systemd looks too.
unitdir = prefix.startswith('/usr') ? prefix / 'lib/systemd/user' : prefix / datadir / 'systemd/user'
configure_file(input: 'data/daypaper-refresh.service.in', output: 'daypaper-refresh.service',
  configuration: config, install: true, install_dir: unitdir)
install_data('data/daypaper-refresh.timer', install_dir: unitdir)

gnome.post_install(glib_compile_schemas: true, gtk_update_icon_cache: true,
  update_desktop_database: true)
subdir('po')
subdir('tests')
