from __future__ import annotations

import logging
from dataclasses import dataclass

from bs4 import BeautifulSoup

from teams_automation_bot.config import Settings
from clients.confluence import ConfluenceClient
from documentation_pipeline.utils.utils_confluence import page_view_url, storage_body_from_text
from models.confluence import (
    InfoPaginaDocumentacao,
    InfoServico,
    MapeamentoEspacoRepositorio,
)
from parsers.confluence_parser import (
    adicionar_linha_mapeamento_espacos,
    criar_pagina_mapeamento_espacos_html,
    criar_pagina_mapeamento_servicos_html,
    parse_storage,
    serialize_storage,
    _confluence_internal_link_cell,
    _link_cell,
    _text_cell,
)
from tests.seed.mock_definitions import MOCK_PROJECTS, MockDocPage, MockProject, MockService

logger = logging.getLogger(__name__)


def _titulo_pagina_mapeamento_servicos(settings: Settings, chave_espaco: str) -> str:
    return f"{settings.confluence_service_map_page_title_prefix} - {chave_espaco}"


def _pagina_mapeamento_servicos_url(settings: Settings, chave_espaco: str, page_id: str) -> str:
    titulo = _titulo_pagina_mapeamento_servicos(settings, chave_espaco)
    slug = titulo.replace(" ", "+")
    return (
        f"{settings.atlassian_base_url}/wiki/spaces/{chave_espaco}"
        f"/pages/{page_id}/{slug}"
    )


@dataclass
class SeededService:
    info: InfoServico
    paginas: list[InfoPaginaDocumentacao]


class ConfluenceSeed:
    def __init__(self, settings: Settings, confluence: ConfluenceClient) -> None:
        self._settings = settings
        self._confluence = confluence

    def run(self, *, dry_run: bool = False) -> None:
        self._ensure_mapping_space(dry_run=dry_run)
        project_map = self._ensure_project_map_page(dry_run=dry_run)
        for project in MOCK_PROJECTS:
            self._seed_project(project, project_map, dry_run=dry_run)


    def _ensure_mapping_space(self, *, dry_run: bool) -> None:
        key = self._settings.confluence_mapping_space_key
        existing = {item["key"] for item in self._confluence.list_spaces()}
        if key in existing:
            logger.info("Espaço de mapeamento já existe: %s", key)
            return
        if dry_run:
            logger.info("[dry-run] Criaria espaço Confluence %s", key)
            return
        self._confluence.create_space(
            key=key,
            name="Mapeamento de Projetos",
            description="Espaço PROJECTSMAP para mapeamento Confluence ↔ Bitbucket",
        )
        logger.info("Espaço de mapeamento criado: %s", key)


    def _ensure_project_map_page(self, *, dry_run: bool) -> dict | None:
        title = self._settings.confluence_project_map_page_title
        key = self._settings.confluence_mapping_space_key
        page = self._confluence.get_page_by_title(key, title)
        if page:
            return page
        if dry_run:
            logger.info("[dry-run] Criaria página de mapeamento de espaços: %s", title)
            return None
        page = self._confluence.create_page(
            chave_espaco=key,
            titulo=title,
            body_storage=criar_pagina_mapeamento_espacos_html(),
        )
        logger.info("Página de mapeamento de espaços criada: %s", title)
        return page


    def _seed_project(self, project: MockProject, project_map: dict | None, *, dry_run: bool) -> None:
        if project_map and not dry_run:
            body = project_map["body"]["storage"]["value"]
            if project.chave_espaco in body and project.repo_slug in body:
                logger.info(
                    "Projeto %s já presente no mapeamento; pulando seed Confluence",
                    project.chave_espaco,
                )
                return

        self._ensure_project_space(project, dry_run=dry_run)
        if dry_run:
            logger.info("[dry-run] Confluence mock para espaço %s", project.chave_espaco)
            return

        seeded_services = self._create_services_and_docs(project)
        service_map_url = self._upsert_service_map_page(project, seeded_services)
        self._append_project_map_row(project, project_map, service_map_url)


    def _ensure_project_space(self, project: MockProject, *, dry_run: bool) -> None:
        existing = {item["key"] for item in self._confluence.list_spaces()}
        if project.chave_espaco in existing:
            logger.info("Espaço do projeto já existe: %s", project.chave_espaco)
            return
        if dry_run:
            return
        self._confluence.create_space(
            key=project.chave_espaco,
            name=project.nome_espaco,
            description=project.descricao_espaco,
        )
        logger.info("Espaço do projeto criado: %s", project.chave_espaco)


    def _create_services_and_docs(self, project: MockProject) -> list[SeededService]:
        map_title = _titulo_pagina_mapeamento_servicos(self._settings, project.chave_espaco)
        map_page = self._confluence.get_page_by_title(project.chave_espaco, map_title)
        parent_id = map_page["id"] if map_page else None

        seeded: list[SeededService] = []
        for mock_service in project.servicos:
            service_page = self._get_or_create_page(
                chave_espaco=project.chave_espaco,
                titulo=mock_service.titulo,
                body_storage=storage_body_from_text(mock_service.descricao),
                parent_id=parent_id,
            )
            if mock_service.labels:
                try:
                    self._confluence.add_labels(service_page["id"], mock_service.labels)
                except Exception:
                    logger.info("Labels já presentes em %s", mock_service.titulo)

            paginas: list[InfoPaginaDocumentacao] = []
            for mock_page in mock_service.paginas:
                paginas.append(self._create_doc_page(project, service_page["id"], mock_page))

            info = InfoServico(
                id_servico=str(service_page["id"]),
                titulo=mock_service.titulo,
                descricao_servico=mock_service.descricao,
                chave_espaco=project.chave_espaco,
                labels=mock_service.labels,
                repository_paths=mock_service.repository_paths,
                paginas_documentacao=paginas,
            )
            seeded.append(SeededService(info=info, paginas=paginas))
        return seeded


    def _create_doc_page(
        self,
        project: MockProject,
        service_page_id: str,
        mock_page: MockDocPage,
    ) -> InfoPaginaDocumentacao:
        page = self._get_or_create_page(
            chave_espaco=project.chave_espaco,
            titulo=mock_page.titulo,
            body_storage=storage_body_from_text(mock_page.corpo),
            parent_id=service_page_id,
        )
        return InfoPaginaDocumentacao(
            id_pagina=str(page["id"]),
            titulo_pagina=page["title"],
            descricao_pagina=mock_page.descricao,
            url_pagina=page_view_url(self._settings.atlassian_base_url, page["id"]),
        )


    def _get_or_create_page(
        self,
        *,
        chave_espaco: str,
        titulo: str,
        body_storage: str,
        parent_id: str | None,
    ) -> dict:
        existing = self._confluence.get_page_by_title(chave_espaco, titulo)
        if existing:
            logger.info("Página já existe: %s", titulo)
            return existing
        return self._confluence.create_page(
            chave_espaco=chave_espaco,
            titulo=titulo,
            body_storage=body_storage,
            parent_id=parent_id,
        )


    def _upsert_service_map_page(self, project: MockProject, services: list[SeededService]) -> str:
        body = self._build_service_map_html(project.chave_espaco, services)
        title = _titulo_pagina_mapeamento_servicos(self._settings, project.chave_espaco)
        existing = self._confluence.get_page_by_title(project.chave_espaco, title)
        if existing:
            self._confluence.update_page(
                page_id=existing["id"],
                titulo=title,
                body_storage=body,
                version_number=existing["version"]["number"],
                message="Seed mock de mapeamento de serviços",
            )
            page_id = str(existing["id"])
        else:
            created = self._confluence.create_page(
                chave_espaco=project.chave_espaco,
                titulo=title,
                body_storage=body,
            )
            page_id = str(created["id"])
        return _pagina_mapeamento_servicos_url(self._settings, project.chave_espaco, page_id)


    def _build_service_map_html(self, chave_espaco: str, services: list[SeededService]) -> str:
        base = criar_pagina_mapeamento_servicos_html(chave_espaco)
        soup = parse_storage(base)
        table = soup.find("table")
        tbody = table.find("tbody") if table else None
        if tbody is None:
            raise ValueError("Tabela de serviços não encontrada no template")

        for seeded in services:
            service = seeded.info
            row = soup.new_tag("tr")
            doc_links = ", ".join(
                f'<a href="{p.url_pagina}">{p.descricao_pagina or p.titulo_pagina}</a>'
                for p in seeded.paginas
            )
            cells = [
                _text_cell(soup, service.id_servico),
                _text_cell(soup, service.descricao_servico),
                _text_cell(soup, service.titulo),
                _text_cell(soup, ", ".join(service.labels)),
                _text_cell(soup, ", ".join(service.repository_paths)),
                BeautifulSoup(f"<td>{doc_links}</td>", "xml").td,
            ]
            for cell in cells:
                row.append(cell)
            tbody.append(row)

        for seeded in services:
            section = soup.new_tag("h2")
            section.string = f"Páginas de documentação — serviço {seeded.info.id_servico}"
            soup.find("div").append(section)
            doc_table = soup.new_tag("table")
            soup.find("div").append(doc_table)
            doc_tbody = soup.new_tag("tbody")
            doc_table.append(doc_tbody)
            header = soup.new_tag("tr")
            for label in ("ID Serviço", "ID Página", "Descrição", "URL", "Título"):
                header.append(_text_cell(soup, label))
            doc_tbody.append(header)
            for pagina in seeded.paginas:
                data_row = soup.new_tag("tr")
                for cell in (
                    _text_cell(soup, seeded.info.id_servico),
                    _text_cell(soup, pagina.id_pagina),
                    _text_cell(soup, pagina.descricao_pagina),
                    _link_cell(soup, pagina.url_pagina, pagina.url_pagina),
                    _confluence_internal_link_cell(
                        soup, pagina.titulo_pagina, chave_espaco
                    ),
                ):
                    data_row.append(cell)
                doc_tbody.append(data_row)

        return serialize_storage(soup)


    def _append_project_map_row(
        self,
        project: MockProject,
        project_map: dict | None,
        service_map_url: str,
    ) -> None:
        project_map = self._confluence.get_page_by_title(
            self._settings.confluence_mapping_space_key,
            self._settings.confluence_project_map_page_title,
        )
        if not project_map:
            raise ValueError("Página de mapeamento de espaços não encontrada")

        mapeamento = MapeamentoEspacoRepositorio(
            chave_espaco=project.chave_espaco,
            url_espaco=f"{self._settings.atlassian_base_url}/wiki/spaces/{project.chave_espaco}",
            bitbucket_repo=project.repo_slug,
            url_bitbucket_repo=(
                f"https://bitbucket.org/{self._settings.bitbucket_workspace}/{project.repo_slug}"
            ),
            pagina_mapeamento_servicos=service_map_url,
            notas=project.notas,
        )
        body = project_map["body"]["storage"]["value"]
        if project.chave_espaco in body and project.repo_slug in body:
            logger.info("Linha de mapeamento já presente para %s", project.chave_espaco)
            return

        updated = adicionar_linha_mapeamento_espacos(body, mapeamento)
        self._confluence.update_page(
            page_id=project_map["id"],
            titulo=project_map["title"],
            body_storage=updated,
            version_number=project_map["version"]["number"],
            message="Seed mock de mapeamento espaço-repositório",
        )
        logger.info("Mapeamento PROJECTSMAP atualizado para %s", project.chave_espaco)
