"""Shared real-input scenarios, consumed by the two desktop drivers."""
import json
import sys


def plan(scenario):
    steps=[]
    def add(op,**kw): steps.append(dict(op=op,**kw))
    def observe(kind,**kw): add('observe',spec=dict(kind=kind,**kw))
    def search(query): add('search',text=query)
    def row(name,enter=False):
        search(name)
        add('enter' if enter else 'click',name=name,role='item')
    def tabs(titles,selected,case=None,sidebar_closed=False):
        extra = {}
        if case: extra['case'] = case
        if sidebar_closed: extra['sidebar_closed'] = True
        observe('tabs',titles=titles,selected=selected,**extra)
    if scenario in ('list','language'):
        locale='vi' if scenario=='language' else 'en'
        observe('list',locale=locale)
        for q in ('cÁCHE','s45-nomatch-7291',''):
            search(q);observe('list',locale=locale,query=q)
    elif scenario=='open':
        observe('list');row('Data table');tabs(['Data table'],'Data table','wide')
        add('key',key='close');tabs([],None)
        row('Rich text',enter=True);tabs(['Rich text'],'Rich text','spans')
        add('key',key='close');tabs([],None)
        add('key',key='palette');add('type',text='Tours: Open Data table');observe('palette');add('key',key='enter')
        tabs(['Data table'],'Data table','wide')
    elif scenario=='variables':
        tabs(['Data table','Rich text'],'Rich text','links',sidebar_closed=True)
        add('click',name='Data table',role='tab');tabs(['Data table','Rich text'],'Data table','selection',sidebar_closed=True)
    elif scenario=='unknown': tabs(['Data table'],'Data table','s45-unknown',sidebar_closed=True)
    elif scenario=='cases-and-close':
        row('Data table');tabs(['Data table'],'Data table','wide')
        add('click',name='empty',role='tab');tabs(['Data table'],'Data table','empty')
        add('key',key='close');tabs([],None)
        row('Data table');tabs(['Data table'],'Data table','empty')
    elif scenario=='own-window':
        row('Layout');observe('own');add('click',name='Run card in its own window',role='button');add('child');observe('own')
    return steps


if __name__=='__main__': print(json.dumps(plan(sys.argv[1]),ensure_ascii=False))
