# The sources are imported as a package named daypaper.
package = custom_target('package', output: 'package', build_by_default: true,
  command: [python, '-c', 'import os, sys; os.makedirs(sys.argv[2], exist_ok=True); p = sys.argv[2] + "/daypaper"; os.path.lexists(p) or os.symlink(sys.argv[1], p)',
    meson.project_source_root() / 'src', '@OUTPUT@'])
test('engine', python, args: files('test_engine.py'), depends: package,
  env: {'DAYPAPER_PATH': meson.current_build_dir() / 'package', 'PYTHONDONTWRITEBYTECODE': '1'})
test('desktop file', find_program('desktop-file-validate'), args: desktop)
test('metainfo', find_program('appstreamcli'), args: ['validate', '--no-net', '--override=url-homepage-missing=info', metainfo])
