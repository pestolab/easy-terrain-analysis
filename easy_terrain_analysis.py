from qgis.PyQt.QtCore import QCoreApplication, QVariant
from qgis.PyQt.QtGui import QColor
from qgis.core import (
    QgsFeature,
    QgsFeatureSink,
    QgsField,
    QgsFields,
    QgsGeometry,
    QgsProcessing,
    QgsProcessingAlgorithm,
    QgsProcessingException,
    QgsProcessingMultiStepFeedback,
    QgsProcessingParameterDistance,
    QgsProcessingParameterEnum,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterFeatureSource,
    QgsProcessingParameterField,
    QgsProcessingParameterNumber,
    QgsProcessingParameterRasterDestination,
    QgsProcessingLayerPostProcessorInterface,
    QgsProcessingUtils,
    QgsRasterBandStats,
    QgsRasterFileWriter,
    QgsRasterLayer,
    QgsRectangle,
    QgsFillSymbol,
    QgsGraduatedSymbolRenderer,
    QgsRendererRange,
    QgsWkbTypes,
)
from qgis.analysis import QgsInterpolator, QgsSlopeFilter

import processing


STYLE_POST_PROCESSORS = []


class ClassVectorStylePostProcessor(QgsProcessingLayerPostProcessorInterface):
    def __init__(self, colors, breaks):
        super().__init__()
        self.colors = colors
        self.breaks = breaks

    def postProcessLayer(self, layer, context, feedback):
        if layer is None:
            return
        ranges = []
        for idx, color in enumerate(self.colors):
            lower = self.breaks[idx]
            upper = self.breaks[idx + 1]
            symbol = QgsFillSymbol.createSimple(
                {
                    "color": color,
                    "outline_color": color,
                    "outline_width": "0",
                }
            )
            label = f"{lower:.2f} - {upper:.2f}"
            ranges.append(QgsRendererRange(lower, upper, symbol, label))
        renderer = QgsGraduatedSymbolRenderer("value", ranges)
        renderer.setMode(QgsGraduatedSymbolRenderer.Custom)
        layer.setRenderer(renderer)
        layer.triggerRepaint()


class EasyTerrainAnalysis(QgsProcessingAlgorithm):
    CONTOURS = "CONTOURS"
    CONTOUR_HEIGHT_FIELD = "CONTOUR_HEIGHT_FIELD"
    POINTS = "POINTS"
    POINT_HEIGHT_FIELD = "POINT_HEIGHT_FIELD"
    SITE = "SITE"
    PIXEL_SIZE = "PIXEL_SIZE"
    BUFFER_DISTANCE = "BUFFER_DISTANCE"
    CLASS_COUNT = "CLASS_COUNT"
    INTERPOLATION_METHOD = "INTERPOLATION_METHOD"
    DISPLAY_DEM = "DISPLAY_DEM"
    ELEVATION_POLYGONS = "ELEVATION_POLYGONS"
    ELEVATION_SITE_ONLY = "ELEVATION_SITE_ONLY"
    SLOPE_POLYGONS = "SLOPE_POLYGONS"
    SLOPE_SITE_ONLY = "SLOPE_SITE_ONLY"

    def tr(self, string):
        return QCoreApplication.translate("EasyTerrainAnalysis", string)

    def createInstance(self):
        return EasyTerrainAnalysis()

    def name(self):
        return "easy_terrain_analysis"

    def displayName(self):
        return self.tr("Easy terrain analysis - elevation/slope MVP")

    def group(self):
        return self.tr("Easy terrain analysis")

    def groupId(self):
        return "easy_terrain"

    def shortHelpString(self):
        return self.tr(
            "Creates a 10 m DEM from contour lines and/or elevation points, "
            "creates elevation and slope pixel polygons, and clips site-only "
            "polygon outputs to the site boundary."
        )

    def initAlgorithm(self, config=None):
        self.addParameter(
            QgsProcessingParameterFeatureSource(
                self.CONTOURS,
                self.tr("Contour line layer"),
                [QgsProcessing.TypeVectorLine],
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterField(
                self.CONTOUR_HEIGHT_FIELD,
                self.tr("Contour elevation field"),
                parentLayerParameterName=self.CONTOURS,
                type=QgsProcessingParameterField.Numeric,
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSource(
                self.POINTS,
                self.tr("Elevation point layer"),
                [QgsProcessing.TypeVectorPoint],
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterField(
                self.POINT_HEIGHT_FIELD,
                self.tr("Point elevation field"),
                parentLayerParameterName=self.POINTS,
                type=QgsProcessingParameterField.Numeric,
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSource(
                self.SITE,
                self.tr("Site boundary layer"),
                [QgsProcessing.TypeVectorPolygon],
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                self.PIXEL_SIZE,
                self.tr("Pixel size"),
                QgsProcessingParameterNumber.Double,
                defaultValue=10.0,
                minValue=0.1,
            )
        )
        self.addParameter(
            QgsProcessingParameterDistance(
                self.BUFFER_DISTANCE,
                self.tr("Display buffer distance"),
                defaultValue=300.0,
                parentParameterName=self.SITE,
                minValue=0.0,
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                self.CLASS_COUNT,
                self.tr("Class count"),
                QgsProcessingParameterNumber.Integer,
                defaultValue=6,
                minValue=2,
                maxValue=20,
            )
        )
        self.addParameter(
            QgsProcessingParameterEnum(
                self.INTERPOLATION_METHOD,
                self.tr("Interpolation method"),
                options=[self.tr("TIN"), self.tr("IDW")],
                defaultValue=0,
            )
        )
        self.addParameter(
            QgsProcessingParameterRasterDestination(
                self.DISPLAY_DEM,
                self.tr("Display DEM"),
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSink(
                self.ELEVATION_POLYGONS,
                self.tr("Elevation class polygons"),
                QgsProcessing.TypeVectorPolygon,
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSink(
                self.ELEVATION_SITE_ONLY,
                self.tr("Elevation site only"),
                QgsProcessing.TypeVectorPolygon,
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSink(
                self.SLOPE_POLYGONS,
                self.tr("Slope class polygons"),
                QgsProcessing.TypeVectorPolygon,
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSink(
                self.SLOPE_SITE_ONLY,
                self.tr("Slope site only"),
                QgsProcessing.TypeVectorPolygon,
            )
        )

    def processAlgorithm(self, parameters, context, model_feedback):
        feedback = QgsProcessingMultiStepFeedback(6, model_feedback)

        contours = self.parameterAsSource(parameters, self.CONTOURS, context)
        contour_field = self.parameterAsString(parameters, self.CONTOUR_HEIGHT_FIELD, context)
        points = self.parameterAsSource(parameters, self.POINTS, context)
        point_field = self.parameterAsString(parameters, self.POINT_HEIGHT_FIELD, context)
        site = self.parameterAsSource(parameters, self.SITE, context)
        pixel_size = self.parameterAsDouble(parameters, self.PIXEL_SIZE, context)
        buffer_distance = self.parameterAsDouble(parameters, self.BUFFER_DISTANCE, context)
        class_count = self.parameterAsInt(parameters, self.CLASS_COUNT, context)
        method = self.parameterAsEnum(parameters, self.INTERPOLATION_METHOD, context)

        if contours is None and points is None:
            raise QgsProcessingException("Provide at least one contour or elevation point layer.")
        if contours is not None and not contour_field:
            raise QgsProcessingException("Choose the contour elevation field.")
        if points is not None and not point_field:
            raise QgsProcessingException("Choose the point elevation field.")
        if site is None:
            raise QgsProcessingException("A site boundary layer is required.")
        if site.sourceCrs().isGeographic():
            raise QgsProcessingException(
                "Use a projected CRS so pixel size and buffer distance are interpreted in meters."
            )

        feedback.setCurrentStep(0)
        site_geometry = self._combined_site_geometry(site)
        display_extent = self._display_extent(site_geometry, buffer_distance)
        extent_string = self._extent_string(display_extent)

        interpolation_data = []
        if contours is not None:
            contour_index = contours.fields().lookupField(contour_field)
            if contour_index < 0:
                raise QgsProcessingException(f"Contour elevation field not found: {contour_field}")
            interpolation_data.append(
                self._interpolation_row(
                    parameters[self.CONTOURS],
                    QgsInterpolator.ValueAttribute,
                    contour_index,
                    1,
                )
            )
        if points is not None:
            point_index = points.fields().lookupField(point_field)
            if point_index < 0:
                raise QgsProcessingException(f"Point elevation field not found: {point_field}")
            interpolation_data.append(
                self._interpolation_row(
                    parameters[self.POINTS],
                    QgsInterpolator.ValueAttribute,
                    point_index,
                    0,
                )
            )

        feedback.setCurrentStep(1)
        dem_output = self.parameterAsOutputLayer(parameters, self.DISPLAY_DEM, context)
        interpolation_alg = "qgis:tininterpolation" if method == 0 else "qgis:idwinterpolation"
        interpolation_params = {
            "INTERPOLATION_DATA": "::|::".join(interpolation_data),
            "EXTENT": extent_string,
            "PIXEL_SIZE": pixel_size,
            "OUTPUT": dem_output,
        }
        if method == 0:
            interpolation_params["METHOD"] = 0
        elif contours is not None and points is None:
            raise QgsProcessingException("IDW requires an elevation point layer in this MVP.")

        processing.run(
            interpolation_alg,
            interpolation_params,
            context=context,
            feedback=feedback,
            is_child_algorithm=True,
        )

        dem_layer = QgsRasterLayer(dem_output, "DEM_10m_display")
        if not dem_layer.isValid():
            dem_layer = QgsProcessingUtils.mapLayerFromString(dem_output, context)
        if dem_layer is None or not dem_layer.isValid():
            raise QgsProcessingException("Could not load the generated DEM.")

        feedback.setCurrentStep(2)
        elevation_min, elevation_max = self._raster_min_max(dem_layer)
        elevation_breaks = self._class_breaks(elevation_min, elevation_max, class_count)
        elevation_sink, elevation_sink_id = self._create_class_polygon_sink(
            parameters,
            context,
            self.ELEVATION_POLYGONS,
            dem_layer.crs(),
        )
        elevation_site_sink, elevation_site_sink_id = self._create_class_polygon_sink(
            parameters,
            context,
            self.ELEVATION_SITE_ONLY,
            dem_layer.crs(),
        )
        self._write_class_polygons(
            dem_layer,
            elevation_breaks,
            elevation_sink,
            elevation_site_sink,
            site_geometry,
        )
        self._set_output_style(context, elevation_sink_id, self._greens(class_count), elevation_breaks)
        self._set_output_style(context, elevation_site_sink_id, self._greens(class_count), elevation_breaks)

        feedback.setCurrentStep(3)
        slope_temp = QgsProcessingUtils.generateTempFilename("display_slope_degrees.tif")
        self._write_slope_raster(dem_layer, slope_temp)

        slope_layer = QgsRasterLayer(slope_temp, "slope_degrees_display")
        if not slope_layer.isValid():
            raise QgsProcessingException("Could not load the generated slope raster.")

        feedback.setCurrentStep(4)
        slope_min, slope_max = self._raster_min_max(slope_layer)
        slope_breaks = self._class_breaks(slope_min, slope_max, class_count)
        slope_sink, slope_sink_id = self._create_class_polygon_sink(
            parameters,
            context,
            self.SLOPE_POLYGONS,
            slope_layer.crs(),
        )
        slope_site_sink, slope_site_sink_id = self._create_class_polygon_sink(
            parameters,
            context,
            self.SLOPE_SITE_ONLY,
            slope_layer.crs(),
        )
        self._write_class_polygons(
            slope_layer,
            slope_breaks,
            slope_sink,
            slope_site_sink,
            site_geometry,
        )
        self._set_output_style(context, slope_sink_id, self._ylorbr(class_count), slope_breaks)
        self._set_output_style(context, slope_site_sink_id, self._ylorbr(class_count), slope_breaks)

        return {
            self.DISPLAY_DEM: dem_output,
            self.ELEVATION_POLYGONS: elevation_sink_id,
            self.ELEVATION_SITE_ONLY: elevation_site_sink_id,
            self.SLOPE_POLYGONS: slope_sink_id,
            self.SLOPE_SITE_ONLY: slope_site_sink_id,
        }

    def _combined_site_geometry(self, site_source):
        combined = None
        for feature in site_source.getFeatures():
            geom = QgsGeometry(feature.geometry())
            if geom.isEmpty():
                continue
            combined = geom if combined is None else combined.combine(geom)
        if combined is None or combined.isEmpty():
            raise QgsProcessingException("Site boundary has no valid geometry.")
        return combined

    def _display_extent(self, site_geometry, buffer_distance):
        combined = QgsGeometry(site_geometry)
        buffered = combined.buffer(buffer_distance, 24)
        return buffered.boundingBox()

    def _interpolation_row(self, layer_source, value_source, attribute_index, source_type):
        return f"{layer_source}::~::{int(value_source)}::~::{int(attribute_index)}::~::{int(source_type)}"

    def _extent_string(self, rect: QgsRectangle):
        return f"{rect.xMinimum()},{rect.xMaximum()},{rect.yMinimum()},{rect.yMaximum()}"

    def _raster_min_max(self, raster_layer):
        stats = raster_layer.dataProvider().bandStatistics(
            1,
            QgsRasterBandStats.Min | QgsRasterBandStats.Max,
            raster_layer.extent(),
            0,
        )
        return stats.minimumValue, stats.maximumValue

    def _create_class_polygon_sink(self, parameters, context, output_name, crs):
        fields = QgsFields()
        fields.append(QgsField("class", QVariant.Int))
        fields.append(QgsField("value", QVariant.Double))
        fields.append(QgsField("min_val", QVariant.Double))
        fields.append(QgsField("max_val", QVariant.Double))
        fields.append(QgsField("label", QVariant.String))
        sink, sink_id = self.parameterAsSink(
            parameters,
            output_name,
            context,
            fields,
            QgsWkbTypes.Polygon,
            crs,
        )
        if sink is None:
            raise QgsProcessingException(self.invalidSinkError(parameters, output_name))
        return sink, sink_id

    def _write_class_polygons(self, raster_layer, breaks, display_sink, site_sink=None, site_geometry=None):
        width = raster_layer.width()
        height = raster_layer.height()
        extent = raster_layer.extent()
        provider = raster_layer.dataProvider()
        block = provider.block(1, extent, width, height)
        pixel_x = extent.width() / width
        pixel_y = extent.height() / height

        for row in range(height):
            y_max = extent.yMaximum() - row * pixel_y
            y_min = y_max - pixel_y
            for col in range(width):
                if block.isNoData(row, col):
                    continue
                value = block.value(row, col)
                class_value = self._class_value(value, breaks)
                class_min = breaks[class_value - 1]
                class_max = breaks[class_value]
                x_min = extent.xMinimum() + col * pixel_x
                x_max = x_min + pixel_x
                polygon = QgsGeometry.fromRect(QgsRectangle(x_min, y_min, x_max, y_max))
                attrs = [
                    class_value,
                    value,
                    class_min,
                    class_max,
                    f"{class_min:.2f} - {class_max:.2f}",
                ]
                self._add_polygon_feature(display_sink, polygon, attrs)

                if site_sink is not None and site_geometry is not None and polygon.intersects(site_geometry):
                    clipped = polygon.intersection(site_geometry)
                    if clipped is not None and not clipped.isEmpty():
                        self._add_polygon_feature(site_sink, clipped, attrs)

    def _add_polygon_feature(self, sink, geometry, attrs):
        feature = QgsFeature()
        feature.setGeometry(geometry)
        feature.setAttributes(attrs)
        sink.addFeature(feature, QgsFeatureSink.FastInsert)

    def _write_slope_raster(self, dem_layer, output_path):
        output_format = QgsRasterFileWriter.driverForExtension(".tif")
        slope_filter = QgsSlopeFilter(dem_layer.source(), output_path, output_format)
        slope_filter.setZFactor(1.0)
        slope_filter.setOutputNodataValue(-9999)
        result = slope_filter.processRaster()
        if result != 0:
            raise QgsProcessingException(f"Could not create slope raster from DEM. Result code: {result}")

    def _class_value(self, value, breaks):
        class_count = len(breaks) - 1
        for idx in range(class_count):
            low = breaks[idx]
            high = breaks[idx + 1]
            if idx == class_count - 1:
                if low <= value <= high:
                    return idx + 1
            elif low <= value < high:
                return idx + 1
        return class_count

    def _class_breaks(self, min_value, max_value, class_count):
        if min_value == max_value:
            max_value = min_value + 1
        interval = (max_value - min_value) / class_count
        return [min_value + interval * i for i in range(class_count + 1)]

    def _set_output_style(self, context, output_id, colors, breaks):
        processor = ClassVectorStylePostProcessor(colors, breaks)
        STYLE_POST_PROCESSORS.append(processor)
        details = context.layerToLoadOnCompletionDetails(output_id)
        details.setPostProcessor(processor)
        context.addLayerToLoadOnCompletion(output_id, details)

    def _greens(self, class_count):
        palette = ["#edf8e9", "#c7e9c0", "#a1d99b", "#74c476", "#31a354", "#006d2c"]
        return self._resample_palette(palette, class_count)

    def _ylorbr(self, class_count):
        palette = ["#ffffd4", "#fed98e", "#fe9929", "#d95f0e", "#993404", "#662506"]
        return self._resample_palette(palette, class_count)

    def _resample_palette(self, palette, class_count):
        if class_count == len(palette):
            return palette
        if class_count < len(palette):
            return palette[:class_count]
        colors = list(palette)
        colors.extend([palette[-1]] * (class_count - len(palette)))
        return colors
