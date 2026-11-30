import json

RECEPTION_SOURCES = {
    "ddd.config.json": json.dumps({
        "ddd_files": {
            "domain": "domain.xml",
            "ontology": "ontology.xml",
            "service_interface": "service_interface.xml"
        }
    }),
    "domain.xml": '''<domain name="ReceptionDomain">
  <goal type="perform" action="top"><plan><findout type="goal"/></plan></goal>
  <goal type="perform" action="collect_visitor_name">
    <plan>
      <findout type="wh_question" predicate="visitor_name"/>
      <signal_action_completion postconfirm="false"/>
    </plan>
  </goal>
</domain>''',
    "ontology.xml": '''<ontology name="ReceptionOntology">
  <action name="collect_visitor_name"/>
  <predicate name="visitor_name" sort="person_name"/>
</ontology>''',
    "service_interface.xml": "<service_interface/>",
}


def write_v1_reception_package(tmp_path):
    package = tmp_path / "reception"
    package.mkdir()
    for filename, content in RECEPTION_SOURCES.items():
        (package / filename).write_text(content, encoding="utf-8")
    return package
