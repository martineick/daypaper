# The sources are imported as a package named daypaper.
package = custom_target('package', output: 'package', build_by_default: true,
  command: [python, '-c', 'import os, sys; os.makedirs(sys.argv[2], exist_ok=True); p = sys.argv[2] + "/daypaper"; os.path.lexists(p) or os.symlink(sys.argv[1], p)',
    meson.project_source_root() / 'src', '@OUTPUT@'])
test('engine', python, args: files('test_engine.py'), depends: package,
  env: {'DAYPAPER_PATH': meson.current_build_dir() / 'package', 'PYTHONDONTWRITEBYTECODE': '1'})
test('places', python, args: files('test_places.py'), depends: package,
  env: {'DAYPAPER_PATH': meson.current_build_dir() / 'package', 'PYTHONDONTWRITEBYTECODE': '1'})
test('kde', python, args: files('test_kde.py'), depends: package,
  env: {'DAYPAPER_PATH': meson.current_build_dir() / 'package', 'PYTHONDONTWRITEBYTECODE': '1'})
test('publish', python, args: files('test_publish.py'), env: {'PYTHONDONTWRITEBYTECODE': '1'})
schemas = custom_target('schemas', output: 'gschemas.compiled',
  depend_files: files('../data' / app_id + '.gschema.xml'),
  command: [find_program('glib-compile-schemas'), '--targetdir', '@OUTDIR@',
    meson.project_source_root() / 'data'])
foreach suite : ['Applying', 'Deleting', 'Changing', 'Locating', 'Converting', 'Recovering', 'Mixing']
  test('portal ' + suite.to_lower(), find_program('dbus-run-session'),
    args: ['--', python, files('test_portal.py'), suite], depends: [package, schemas],
    env: {'DAYPAPER_PATH': meson.current_build_dir() / 'package', 'PYTHONDONTWRITEBYTECODE': '1',
          'GSETTINGS_SCHEMA_DIR': meson.current_build_dir(), 'DAYPAPER_APP_ID': app_id})
endforeach
test('desktop file', find_program('desktop-file-validate'), args: desktop)
test('metainfo', find_program('appstreamcli'), args: ['validate', '--no-net', metainfo])
