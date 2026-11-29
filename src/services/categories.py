"""Validate and manage categories."""

import logging
import sqlite3

from src.repositories.categories import CategoryRepository
from src.services.errors import DataReadError, DataWriteError

LOGGER = logging.getLogger("personal_finance")


class CategoryValidationError(Exception):
    """Report a category field that violates a validation rule."""

    def __init__(self, message: str, field: str, rule: str) -> None:
        """Store the message and the field and rule used in the API error."""
        super().__init__(message)
        self.message = message
        self.field = field
        self.rule = rule


class CategoryConflictError(Exception):
    """Report a duplicate category name within the same type."""

    pass


class CategoryNotFoundError(Exception):
    """Report a category lookup that found no matching identifier."""

    pass


class CategoryInUseError(Exception):
    """Report an attempt to delete a referenced category."""

    pass


class CategoryService:
    """Enforce category name and deletion rules around persistence."""

    def __init__(self, repository: CategoryRepository) -> None:
        """Bind the service to its persistence dependencies."""
        self.repository = repository

    def create(self, name: str, category_type: str) -> dict[str, object]:
        """Normalize the name and create a category unique within its type.

        :param name: Name to trim and validate before saving.
        :param category_type: Category type already validated by the API.
        :return: The committed category with its assigned ID.
        :raises CategoryValidationError: The trimmed name is invalid.
        :raises CategoryConflictError: The name is already in use within the type.
        :raises DataWriteError: The category could not be saved.
        :raises DataReadError: The preliminary uniqueness lookup fails.
        """
        normalized_name = self.normalize_name(name)

        name_key = normalized_name.casefold()
        try:
            name_exists = self.repository.exists_by_name_key(category_type, name_key)
        except sqlite3.Error as exception:
            raise DataReadError("Збережені дані неможливо прочитати.") from exception
        if name_exists:
            raise CategoryConflictError(
                "Category з такою назвою вже існує в межах цього типу."
            )

        try:
            category = self.repository.create(
                normalized_name,
                name_key,
                category_type,
            )
        except sqlite3.IntegrityError as exception:
            raise CategoryConflictError(
                "Category з такою назвою вже існує в межах цього типу."
            ) from exception
        except sqlite3.Error as exception:
            raise DataWriteError(
                "Результат зміни неможливо стійко й атомарно зберегти."
            ) from exception

        LOGGER.info(
            "category_created id=%s type=%s",
            category["id"],
            category["type"],
        )
        return category

    @staticmethod
    def normalize_name(name: str) -> str:
        """Trim and validate the display name before checking uniqueness.

        :param name: User-supplied category name.
        :return: The validated name without leading or trailing whitespace.
        :raises CategoryValidationError: The trimmed name is empty or too long.
        """
        normalized_name = name.strip()
        if not 1 <= len(normalized_name) <= 50:
            raise CategoryValidationError(
                "Поле name після видалення крайніх пробілів "
                "повинно містити від 1 до 50 символів.",
                "name",
                "normalized_length_1_to_50",
            )
        return normalized_name

    def list_all(self) -> list[dict[str, object]]:
        """Return categories in ID order.

        :raises DataReadError: Stored categories could not be read.
        """
        try:
            categories = self.repository.list_all()
        except sqlite3.Error as exception:
            raise DataReadError("Збережені дані неможливо прочитати.") from exception
        LOGGER.info("categories_listed count=%s", len(categories))
        return categories

    def rename(self, category_id: int, name: str) -> dict[str, object]:
        """Change the name of an existing category without changing its identity.

        :param category_id: ID of the category to rename.
        :param name: Replacement name to trim and validate.
        :return: The updated category with its original ID and type.
        :raises CategoryValidationError: The trimmed name is invalid.
        :raises CategoryNotFoundError: The category is absent.
        :raises CategoryConflictError: Another category of the same type uses the name.
        :raises DataWriteError: The rename could not be completed.
        """
        normalized_name = self.normalize_name(name)
        try:
            category = self.repository.get_by_id(category_id)
            if category is None:
                raise CategoryNotFoundError("Ресурс з указаним ID не існує.")

            name_key = normalized_name.casefold()
            if self.repository.name_key_exists_for_other_category(
                category_id,
                str(category["type"]),
                name_key,
            ):
                raise CategoryConflictError(
                    "Category з такою назвою вже існує в межах цього типу."
                )

            renamed = self.repository.rename(category_id, normalized_name, name_key)
            if renamed is None:
                raise CategoryNotFoundError("Ресурс з указаним ID не існує.")
        except (CategoryNotFoundError, CategoryConflictError):
            raise
        except sqlite3.IntegrityError as exception:
            raise CategoryConflictError(
                "Category з такою назвою вже існує в межах цього типу."
            ) from exception
        except sqlite3.Error as exception:
            raise DataWriteError(
                "Результат зміни неможливо стійко й атомарно зберегти."
            ) from exception

        LOGGER.info("category_renamed id=%s type=%s", renamed["id"], renamed["type"])
        return renamed

    def delete(self, category_id: int) -> None:
        """Remove an unused category.

        :param category_id: ID of the category to remove.
        :raises CategoryInUseError: A transaction references the category.
        :raises CategoryNotFoundError: The category is absent.
        :raises DataWriteError: The delete could not be completed.
        """
        try:
            deleted = self.repository.delete(category_id)
        except sqlite3.IntegrityError as exception:
            raise CategoryInUseError(
                "Category не можна видалити, оскільки її використовує Transaction."
            ) from exception
        except sqlite3.Error as exception:
            raise DataWriteError(
                "Результат зміни неможливо стійко й атомарно зберегти."
            ) from exception
        if not deleted:
            raise CategoryNotFoundError("Ресурс з указаним ID не існує.")
        LOGGER.info("category_deleted id=%s", category_id)
