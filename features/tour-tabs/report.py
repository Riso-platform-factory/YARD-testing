"""Retain native evidence and judge the final process traces again."""
import importlib.util
from pathlib import Path


def rows(report, feature, os_name):
    spec=importlib.util.spec_from_file_location('tour_tabs_checks',Path(__file__).with_name('checks.py'))
    checks=importlib.util.module_from_spec(spec);spec.loader.exec_module(checks)
    result=[report.read_case(name,os_name) for name in feature['cases'][os_name]]
    for row in result:
        directory=report.ROOT/row['case']
        row['evidence'].extend(p.relative_to(report.ROOT).as_posix() for p in directory.rglob('*.json'))
        if row['status']=='PASS':
            try:
                checks.trace_check(directory,row['case'][10:])
                if row['case']=='tour-tabs-variables':checks.trace_check(directory/'unknown','unknown')
            except (AssertionError,ValueError,OSError) as error:
                row['status']='FAIL';row['detail']+=' '+str(error)
    return result
